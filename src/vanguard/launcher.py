"""Human-facing local-agent launcher; existing CLI remains available for automation."""
import argparse
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .agents import ChatClient, make_plan, private
from .contracts import ContractError, RouteError
from .process import background_process_kwargs, git, run
from .profiles import DEFAULT_PROFILE, authorize_codex, resolve_profile, saved_runtime, saved_selection
from .storage import save_json, write_bytes


def create_project(path):
    path = Path(path).expanduser().resolve()
    if path.exists() and any(path.iterdir()):
        raise ValueError("New project directory must be empty; existing user files are never auto-committed")
    path.mkdir(parents=True, exist_ok=True)
    write_bytes(path / "README.md", ("# " + path.name + "\n\nProject managed with Vanguard.\n").encode())
    write_bytes(path / ".gitignore", b"__pycache__/\n*.pyc\nnode_modules/\n.venv/\n.env\n.env.*\n!.env.example\n")
    git(path, "init", "-b", "main")
    git(path, "add", "README.md", ".gitignore")
    git(path, "-c", "user.name=Vanguard", "-c", "user.email=vanguard@localhost", "-c", "core.hooksPath=",
        "commit", "-m", "chore: initialize project")
    return path


def execute_request(repo, request, jobs_dir, planner, model, approve, config_file=None, max_sessions=None,
                    worker_profile=DEFAULT_PROFILE, *, requirements=None, job_dir=None, worker_backend=None, skills_root=None):
    prepared = prepare_request(repo, request, jobs_dir, planner, backend=worker_profile, model=model,
                               requirements=requirements, job_dir=job_dir, worker_backend=worker_backend, skills_root=skills_root)
    if not approve(prepared["plan"], prepared["plan_path"]):
        return {**prepared, "status": "planned"}
    from .cli import main as cli_main
    return execute_prepared_plan(prepared["job_dir"], worker_profile, model, config_file, max_sessions,
                                 runner=cli_main)


def prepare_request(repo, request, jobs_dir, planner, backend=DEFAULT_PROFILE, model=None, *,
                    requirements=None, job_dir=None, worker_backend=None, skills_root=None, mode="write"):
    """Create durable intake, design and task artifacts without starting workers."""
    repo = Path(repo).resolve()
    if mode == "audit":
        from .audit_snapshot import create_snapshot
        from .goals import audit_goal

        goal_id = audit_goal(jobs_dir, repo, request, (requirements or {}).get("goal_id"))
        return {**create_snapshot(repo), "goal_id": goal_id}
    if mode != "write":
        raise ValueError("Preparation mode must be write or audit")
    if not request.strip():
        raise ValueError("Describe the desired result first")
    from .requirements_formalizer import require_ready
    from .intake_workflow import planning_request, write_workflow
    if requirements is None:
        requirements = require_ready(request)
    if requirements["gaps"]:
        raise ValueError("Unresolved requirements")
    from .goals import ensure_goal

    goal_store, goal_id = ensure_goal(jobs_dir, repo, request, requirements)
    base_head = git(repo, "rev-parse", "HEAD")
    if git(repo, "status", "--porcelain"):
        raise ValueError("Project must be clean; save existing user changes before starting")
    job = job_dir or Path(jobs_dir) / uuid.uuid4().hex[:12]
    if job_dir is None:
        job.mkdir(parents=True, exist_ok=False)
    elif (job.resolve().parent != Path(jobs_dir).resolve() or (job / "plan.json").exists()
          or (job / "lifecycle.json").exists()):
        raise ValueError("Invalid or already planned intake")
    request_path, plan_path = job / "request.md", job / "plan.json"
    write_bytes(request_path, request.encode())
    files = [f for f in git(repo, "ls-files").splitlines() if not private(f)]
    original_request = planning_request(repo, request)
    request = original_request
    for attempt in range(2):
        try:
            plan = make_plan(planner, request, files, requirements=requirements,
                             worker_backend=worker_backend or backend, skills_root=skills_root)
            break
        except RouteError:
            raise
        except (ContractError, json.JSONDecodeError) as error:
            if attempt == 1:
                raise
            request = original_request + "\nYour previous plan was invalid. Fix this schema error: " + str(error)[:1000]
    plan = goal_store.bind_plan(goal_id, repo, plan)
    save_json(plan_path, plan)
    plan_sha256 = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    write_workflow(job, plan, requirements, plan_sha256)
    prototype = plan.get("prototype") or {}
    lifecycle = {
        "version": 1,
        "job_id": job.name,
        "repo": str(repo),
        "goal": plan["goal"],
        "base_head": base_head,
        "plan_sha256": plan_sha256,
        "workflow": "workflow.json",
        "backend": backend,
        "model": model,
        "phase": "planned",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "stages": [
            {"id": "discovery", "status": "complete", "artifact": str(request_path)},
            {"id": "design", "status": "complete", "artifact": "plan.json:spec"},
            {"id": "prototype", "status": "required" if prototype.get("needed") is True else "not_required",
             "artifact": prototype.get("artifact", ""), "reason": prototype.get("reason", "")},
            {"id": "decomposition", "status": "complete", "artifact": "plan.json:tasks"},
            {"id": "implementation", "status": "pending"},
            {"id": "verification", "status": "pending"},
            {"id": "security_review", "status": "review_required",
             "risk_review": plan.get("risk_review", {"risk": "unassessed"})},
            {"id": "release", "status": "review_required"},
            {"id": "maintenance", "status": "pending"},
        ],
    }
    lifecycle_path = job / "lifecycle.json"
    save_json(lifecycle_path, lifecycle)
    return {"status": "planned", "job_dir": job, "plan_path": plan_path,
            "backend": backend, "model": model,
            "request_path": request_path, "lifecycle_path": lifecycle_path, "plan": plan}


def execute_prepared_plan(job_dir, worker_profile, model=None, config_file=None, max_sessions=None,
                          on_output=None, runner=None):
    """Execute an approved saved plan after confirming the source tree has not changed."""
    from .cli import ROOT

    if not worker_profile:
        raise ValueError("Saved plan has no worker profile. Prepare it again with an explicit profile.")
    job = Path(job_dir).resolve()
    manifest_path, plan_path = job / "lifecycle.json", job / "plan.json"
    lifecycle = json.loads(manifest_path.read_text(encoding="utf-8"))
    if hashlib.sha256(plan_path.read_bytes()).hexdigest() != lifecycle.get("plan_sha256"):
        raise ValueError("Saved plan changed after review; prepare and review a fresh plan")
    if lifecycle.get("workflow"):
        from .intake_workflow import verify_workflow

        if lifecycle["workflow"] != "workflow.json":
            raise ValueError("Invalid workflow reference")
        verify_workflow(job, json.loads(plan_path.read_text(encoding="utf-8")), lifecycle["plan_sha256"])
    repo = Path(lifecycle["repo"]).resolve()
    current_head = git(repo, "rev-parse", "HEAD")
    if current_head != lifecycle["base_head"] or git(repo, "status", "--porcelain"):
        raise ValueError("Project changed after planning; prepare a fresh plan from the current Git state")
    lifecycle["phase"] = "running"
    lifecycle["updated_at"] = datetime.now(timezone.utc).isoformat()
    for stage in lifecycle["stages"]:
        if stage["id"] == "implementation":
            stage["status"] = "in_progress"
    save_json(manifest_path, lifecycle)
    run_dir = job.parent.parent / "runs" / job.name
    root = Path(config_file).resolve().parent if config_file else ROOT
    argv = (["--config", str(config_file)] if config_file else []) + [
        "run", str(plan_path), "--repo", str(repo), "--run-dir", str(run_dir),
        "--profile", worker_profile, "--progress", "--base-head", lifecycle["base_head"]]
    if model:
        argv.extend(["--model", model])
    if max_sessions is not None:
        argv.extend(["--max-sessions", str(max_sessions)])
    if runner:
        with contextlib.redirect_stdout(io.StringIO()):
            code = runner(argv)
    else:
        cli_python = os.environ.get("VANGUARD_PYTHON", sys.executable)
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        try:
            process = subprocess.Popen([cli_python, "-m", "vanguard.cli", *argv], cwd=root, env=env,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                       encoding="utf-8", errors="replace", **background_process_kwargs())
            for line in process.stdout:
                if on_output:
                    on_output(line.rstrip("\r\n"))
            code = process.wait()
        except OSError as error:
            lifecycle["phase"] = "failed"
            lifecycle["failure"] = str(error)
            lifecycle["updated_at"] = datetime.now(timezone.utc).isoformat()
            save_json(manifest_path, lifecycle)
            raise RuntimeError("Could not start Vanguard worker process") from error
    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    status = state.get("status", "failed")
    if state.get("goal"):
        lifecycle["goal"] = state["goal"]
    lifecycle["phase"] = status
    lifecycle["updated_at"] = datetime.now(timezone.utc).isoformat()
    for stage in lifecycle["stages"]:
        if stage["id"] == "implementation":
            stage["status"] = "complete" if status == "complete" else status
        elif stage["id"] == "verification":
            stage["status"] = "passed" if status == "complete" else status
    save_json(manifest_path, lifecycle)
    return {"status": status, "plan_path": plan_path, "request_path": job / "request.md",
            "lifecycle_path": manifest_path, "run_dir": run_dir,
            "integration_path": state.get("integration_path"), "exit_code": code}


def ensure_model(cfg, root, preferred=None, interactive=True, log=print):
    """Only local LM Studio is started; no model weights or accounts are downloaded."""
    p = cfg["profiles"]["lmstudio"]
    client = ChatClient(p["base_url"], model=preferred, key_env=p.get("key_env", "LM_STUDIO_API_TOKEN"), timeout=5)
    try:
        response = client.request("/api/v1/models")
    except urllib.error.URLError:
        if not shutil.which("lms"):
            raise RuntimeError("Откройте LM Studio → Developer и запустите локальный сервер на порту 1234") from None
        log("Запускаю локальный сервер LM Studio…")
        started = run(["lms", "server", "start", "--bind", "127.0.0.1", "--port", "1234"], root, 60)
        if started["code"]:
            raise RuntimeError(started["output"][-1500:])
        response = client.request("/api/v1/models")
    models = [m for m in response.get("models", []) if m.get("type") in ("llm", "vlm")
              and m.get("capabilities", {}).get("trained_for_tool_use", True)]
    if not models:
        raise ValueError("LM Studio не вернул языковые модели. Загрузите Qwen в LM Studio и повторите запуск")
    choices = []
    for m in models:
        key = m.get("key") or m.get("id")
        if not key:
            continue
        for i in m.get("loaded_instances", []):
            choices.append({"key": key, "id": i["id"], "context": i.get("config", {}).get("context_length"),
                            "loaded": True})
        if not m.get("loaded_instances"):
            choices.append({"key": key, "id": key, "loaded": False})
    cache_path = root / ".vanguard/ui.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    preferred_key = (cache.get("model_key") if preferred and cache.get("model") == preferred else preferred)
    default = next((i for i, c in enumerate(choices)
                    if c["id"] == (preferred or cache.get("model")) or c["key"] == preferred_key), None)
    if default is None:
        default = next((i for i, c in enumerate(choices) if c["loaded"]), None)
    if default is None:
        default = next((i for i, c in enumerate(choices) if "qwen3.8-9b" in c["key"].lower()), 0)
    if interactive:
        log("\nЛокальные модели:")
        for i, choice in enumerate(choices, 1):
            suffix = f"загружена, окно {choice.get('context', '?')}" if choice["loaded"] else "есть на диске"
            log(f"  {i}. {choice['id']} — {suffix}")
        answer = input(f"Модель [{default + 1}]: ").strip()
        index = int(answer) - 1 if answer else default
    else:
        index = default
    if not 0 <= index < len(choices):
        raise ValueError("Нет такой модели")
    selected = choices[index]
    if not selected["loaded"]:
        if not shutil.which("lms"):
            raise ValueError("Загрузите эту модель в LM Studio вручную")
        log("Загружаю модель с окном 32768; для большего окна можно заранее загрузить её в LM Studio…")
        loaded = run(["lms", "load", selected["key"], "--identifier", "vanguard-local",
                      "--context-length", "32768", "--yes"], root, 180)
        if loaded["code"]:
            raise RuntimeError(loaded["output"][-1500:])
        selected["id"] = "vanguard-local"
    save_json(cache_path, {**cache, "model": selected["id"], "model_key": selected["key"]})
    return selected["id"]


def codex_executable(cfg, root):
    executable = cfg["profiles"]["codex"].get("executable", "codex")
    if "/" in executable or "\\" in executable:
        path = (Path(root) / executable).resolve()
        if not path.is_file():
            raise ValueError(f"Codex CLI не найден: {path}")
        return str(path)
    resolved = shutil.which(executable)
    if not resolved:
        raise ValueError(f"Codex CLI не найден в PATH: {executable}")
    return resolved


def codex_account_status(cfg, root, require_chatgpt=False):
    executable = codex_executable(cfg, root)
    result = run([executable, "login", "status"], root, 30)
    status = result["output"].lower()
    identity = "chatgpt" if result["code"] == 0 and "logged in using chatgpt" in status else (
        "api-key" if result["code"] == 0 and "api key" in status else "signed-out")
    if require_chatgpt and identity != "chatgpt":
        raise ValueError("Для расхода лимита ChatGPT Plus нужен Codex CLI, авторизованный через ChatGPT. "
                         "В PowerShell выполните: codex login, выберите Sign in with ChatGPT, затем повторите.")
    return identity


def resumable_runs(root):
    root = Path(root).resolve()
    fixtures = (root / ".vanguard/demo").resolve()
    saved = []
    for state_path in (root / ".vanguard/runs").glob("*/state.json"):
        data = json.loads(state_path.read_text(encoding="utf-8"))
        if data.get("status") == "complete":
            continue
        if Path(data["repo"]).resolve().is_relative_to(fixtures):
            continue
        saved.append((state_path, data, saved_runtime(state_path.parent)))
    saved.sort(key=lambda row: row[0].stat().st_mtime, reverse=True)
    return saved


def show_result(result):
    names = {"complete": "Готово: все проверки пройдены", "paused": "Работа сохранена. Можно продолжить",
             "planned": "План сохранён без запуска", "failed": "Работа остановлена; посмотрите причину ошибки",
             "interrupted": "Запуск прерван; сохранённую задачу можно продолжить"}
    print("\n" + names.get(result["status"], result["status"]))
    for key, label in (("plan_path", "План"), ("run_dir", "Состояние"), ("integration_path", "Результат")):
        if result.get(key):
            print(f"{label}: {result[key]}")
    print("Основная рабочая копия проекта сохраняется. Готовые изменения находятся в отдельной ветке.")


def menu(cfg, root, config_file=None):
    from .cli import main as cli_main, planner_for
    root = Path(root)
    config_file = Path(config_file).resolve() if config_file else root / "harness.toml"
    config_args = ["--config", str(config_file)] if config_file.is_file() else []
    while True:
        print("\nVANGUARD — агенты\n1. Новая задача\n2. Продолжить сохранённую работу\n"
              "3. Проверить / загрузить LM Studio\n4. Проверочный пример с реальным локальным агентом\n"
              "5. Проверить вход Codex / ChatGPT\n6. Создать исследовательское пространство\n"
              "7. Инициализировать общую базу знаний\n"
              "8. Посмотреть самообучение Harness и проверить предложения\n"
              "9. Найти и просмотреть прошлую сессию\n0. Выход")
        try:
            option = input("Выбор [1]: ").strip() or "1"
            if option == "0":
                return 0
            if option == "3":
                model = ensure_model(cfg, root)
                print("Модель готова:", model)
                continue
            if option == "4":
                model = ensure_model(cfg, root)
                demo = root / "tools/demo.py"
                if not demo.is_file():
                    print("Демо-скрипт не входит в установленный пакет (tools/demo.py отсутствует).")
                    continue
                result = run([sys.executable, str(demo), "--profile", "lmstudio", "--model", model],
                             root, 1800)
                print(result["output"])
                continue
            if option == "5":
                identity = codex_account_status(cfg, root)
                labels = {"chatgpt": "выполнен вход через ChatGPT; Codex будет расходовать лимит плана",
                          "api-key": "вход через API key; это отдельный API-биллинг",
                          "signed-out": "вход в Codex не выполнен"}
                print("Codex:", labels[identity])
                continue
            if option == "6":
                repo_text = input("Папка Git-проекта для материалов исследования: ").strip().strip('"')
                slug = input("Короткий ID латиницей, например ai-safety: ").strip()
                question = input("Главный исследовательский вопрос: ").strip()
                code = cli_main([*config_args, "research", "init", "--repo", repo_text,
                                 "--slug", slug, "--question", question])
                print("Создание завершилось с кодом", code)
                continue
            if option == "7":
                code = cli_main([*config_args, "research", "kb-init"])
                print("Инициализация общей базы знаний завершилась с кодом", code)
                continue
            if option == "8":
                from .learning import project_learning_dir
                repo_text = input("Путь к Git-проекту: ").strip().strip('"')
                if not repo_text:
                    print("Укажите папку проекта.")
                    continue
                repo = Path(repo_text).expanduser().resolve()
                code = cli_main([*config_args, "learn", "status",
                                 "--repo", str(repo)])
                report = project_learning_dir(root / ".vanguard/learning", repo) / "REPORT.json"
                if code == 0 and report.exists():
                    data = json.loads(report.read_text(encoding="utf-8"))
                    pending = data.get("pending_proposals", [])
                    if pending:
                        ids = {proposal["id"] for proposal in pending}
                        proposal_id = input("ID предложения для review (Enter — пропустить): ").strip()
                        if proposal_id:
                            if proposal_id not in ids:
                                print("Этот ID не относится к ожидающим review предложениям проекта.")
                                continue
                            decision = input("a — принять урок, r — отклонить [Enter — пропустить]: ").strip().lower()
                            if decision in ("a", "r"):
                                review_code = cli_main([*config_args, "learn", "review",
                                                        "--repo", str(repo), "--proposal", proposal_id,
                                                        "--decision", "approve" if decision == "a" else "reject"])
                                print("Review завершён с кодом", review_code)
                continue
            if option == "9":
                repo_text = input("Путь к Git-проекту: ").strip().strip('"')
                client = input("Источник [harness/codex/opencode/pi, Enter — harness]: ").strip().lower() or "harness"
                code = cli_main([*config_args, "sessions", "list", "--client", client,
                                 "--repo", repo_text or "."])
                if code != 0:
                    continue
                session_id = input("Точный ID сессии для просмотра (Enter — закончить): ").strip()
                if not session_id:
                    continue
                code = cli_main([*config_args, "sessions", "show", "--client", client,
                                 "--id", session_id, "--repo", repo_text or "."])
                if code == 0:
                    target_task = input("Задача для локального handoff preview (Enter — пропустить): ").strip()
                    if target_task:
                        cli_main([*config_args, "sessions", "handoff", "--client", client,
                                  "--id", session_id, "--repo", repo_text or ".", "--task", target_task])
                continue
            if option == "2":
                saved = resumable_runs(root)
                if not saved:
                    print("Незавершённых пользовательских запусков нет.")
                    continue
                for i, (path, state, _) in enumerate(saved[:12], 1):
                    print(f"{i}. {path.parent.name}: {state['status']} — {state['repo']}")
                index = int(input("Номер [1]: ").strip() or "1") - 1
                if not 0 <= index < min(12, len(saved)):
                    raise ValueError("Нет такого запуска")
                path, state, routing = saved[index]
                if state["status"] == "failed":
                    print("Этот запуск завершился ошибкой. Сначала изучите state.json; "
                          "явный --retry-failed начинает новую попытку и сохраняет старую.")
                    continue
                argv = [*config_args, "resume", str(path.parent), "--progress"]
                if saved_selection(routing) is None:
                    profile = input("Профиль не сохранён. Укажите имя профиля для продолжения: ").strip()
                    if not profile:
                        continue
                    resolve_profile(cfg, profile)
                    argv.extend(["--profile", profile])
                code = cli_main(argv)
                print("Продолжение завершилось с кодом", code)
                continue
            if option != "1":
                print("Выберите пункт 0–9.")
                continue
            raw_path = input("Папка проекта (существующий Git-проект или новая пустая папка): ").strip().strip('"')
            if not raw_path:
                raise ValueError("Укажите папку проекта")
            repo = Path(raw_path).expanduser().resolve()
            if not repo.exists() or not any(repo.iterdir()):
                repo = create_project(repo)
                print("Создан новый проект:", repo)
            else:
                git(repo, "rev-parse", "HEAD")
                if git(repo, "status", "--porcelain"):
                    raise ValueError("В проекте есть несохранённые изменения. Сохраните их коммитом перед запуском")
            print("Опишите результат и важные условия. Для окончания ввода — отдельная строка с точкой:")
            lines = []
            while (line := input()) != ".":
                lines.append(line)
            request = "\n".join(lines).strip()
            from . import requirements_intake as intake
            jobs = root / ".vanguard/jobs"
            if request.startswith("/resume "):
                job = jobs / request.split(maxsplit=1)[1]
                state = intake.load_pending(jobs, job)
                if (not state or state.get("completed") or state["route"] != "menu"
                        or state["repo"] != str(repo)):
                    raise ValueError("Нет ожидающего запроса с таким ID в этом проекте")
                request, decision = state["request"], None
            else:
                job, state, decision = intake.start(jobs, "menu", request, repo, {})
            if job:
                decision = intake.collect(job, state, decision)
                if decision["gaps"]:
                    print("Для продолжения введите вместо запроса /resume", job.name)
                    continue
            choices = ", ".join(cfg.get("profiles", {}))
            engine = input(f"Профиль исполнителя ({choices}, Enter — по умолчанию): ").strip()
            worker_profile, selected = resolve_profile(cfg, {"1": "codex", "2": "lmstudio"}.get(engine, engine))
            authorize_codex(selected, root, codex_account_status)
            if worker_profile == "lmstudio" and selected["backend"] == "local":
                selected["model"] = ensure_model(cfg, root, selected.get("model"))
            model = selected.get("model")
            planner = planner_for(selected, cfg, root, repo)
            def approve(plan, path):
                print("\n" + plan["name"] + "\n" + plan["spec"])
                for i, task in enumerate(plan["tasks"], 1):
                    print(f"{i}. {task['title']} | после: {', '.join(task.get('depends_on', [])) or 'сразу'}")
                    print("   Файлы:", ", ".join(task["paths"]))
                    print("   Проверки:", json.dumps(task["checks"], ensure_ascii=False))
                print("Полный план:", path)
                return input("Enter — запустить этот план; n — только сохранить: ").strip().lower() not in ("n", "нет")
            print("Готовлю спецификацию и небольшие задачи…")
            result = execute_request(repo, request, root / ".vanguard/jobs", planner, model, approve,
                                     config_file=config_file, worker_profile=worker_profile,
                                     requirements=decision, job_dir=job, worker_backend=selected["backend"],
                                     skills_root=root / ".agents/skills")
            show_result(result)
        except (EOFError, KeyboardInterrupt):
            print("\nВыход. Уже записанные контрольные точки остаются на диске.")
            return 0
        except Exception as error:
            print("\nОшибка:", error)


def main():
    from .cli import config
    parser = argparse.ArgumentParser(description="Vanguard: меню запуска локальных агентов")
    parser.add_argument("--config")
    args = parser.parse_args()
    cfg, root = config(args)
    return menu(cfg, root, config_file=args.config)


if __name__ == "__main__":
    raise SystemExit(main())
