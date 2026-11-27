"""Human-facing local-agent launcher; existing CLI remains available for automation."""
import argparse
import contextlib
import io
import json
import shutil
import sys
import urllib.error
import uuid
from pathlib import Path

from .agents import ChatClient, make_plan, private
from .contracts import ContractError
from .process import git, run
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
                    worker_profile="lmstudio"):
    from .cli import main as cli_main
    repo = Path(repo).resolve()
    if not request.strip():
        raise ValueError("Describe the desired result first")
    git(repo, "rev-parse", "HEAD")
    if git(repo, "status", "--porcelain"):
        raise ValueError("Project must be clean; save existing user changes before starting")
    job = Path(jobs_dir) / uuid.uuid4().hex[:12]
    job.mkdir(parents=True)
    request_path, plan_path = job / "request.md", job / "plan.json"
    write_bytes(request_path, request.encode())
    files = [f for f in git(repo, "ls-files").splitlines() if not private(f)]
    original_request = request
    for attempt in range(2):
        try:
            plan = make_plan(planner, request, files)
            break
        except (ContractError, json.JSONDecodeError) as error:
            if attempt == 1:
                raise
            request = original_request + "\nYour previous plan was invalid. Fix this schema error: " + str(error)[:1000]
    save_json(plan_path, plan)
    result = {"status": "planned", "plan_path": plan_path, "request_path": request_path}
    if not approve(plan, plan_path):
        return result
    run_dir = job.parent.parent / "runs" / job.name
    argv = (["--config", str(config_file)] if config_file else []) + [
        "run", str(plan_path), "--repo", str(repo), "--run-dir", str(run_dir),
        "--profile", worker_profile, "--progress"]
    if model:
        argv.extend(["--model", model])
    if max_sessions is not None:
        argv.extend(["--max-sessions", str(max_sessions)])
    with contextlib.redirect_stdout(io.StringIO()):
        code = cli_main(argv)
    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    return {**result, "status": state.get("status", "failed"), "run_dir": run_dir,
            "integration_path": state.get("integration_path"), "exit_code": code}


def ensure_model(cfg, root, preferred=None):
    """Only local LM Studio is started; no model weights or accounts are downloaded."""
    p = cfg["profiles"]["lmstudio"]
    client = ChatClient(p["base_url"], model=preferred, key_env=p.get("key_env", "LM_STUDIO_API_TOKEN"), timeout=5)
    try:
        response = client.request("/api/v1/models")
    except urllib.error.URLError:
        if not shutil.which("lms"):
            raise RuntimeError("Откройте LM Studio → Developer и запустите локальный сервер на порту 1234") from None
        print("Запускаю локальный сервер LM Studio…")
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
    print("\nЛокальные модели:")
    for i, choice in enumerate(choices, 1):
        suffix = f"загружена, окно {choice.get('context', '?')}" if choice["loaded"] else "есть на диске"
        print(f"  {i}. {choice['id']} — {suffix}")
    answer = input(f"Модель [{default + 1}]: ").strip()
    index = int(answer) - 1 if answer else default
    if not 0 <= index < len(choices):
        raise ValueError("Нет такой модели")
    selected = choices[index]
    if not selected["loaded"]:
        if not shutil.which("lms"):
            raise ValueError("Загрузите эту модель в LM Studio вручную")
        print("Загружаю модель с окном 32768; для большего окна можно заранее загрузить её в LM Studio…")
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
        runtime_path = state_path.parent / "runtime.json"
        if not runtime_path.exists():
            continue
        data = json.loads(state_path.read_text(encoding="utf-8"))
        routing = json.loads(runtime_path.read_text(encoding="utf-8"))
        if data.get("status") == "complete" or routing.get("selected", {}).get("backend") not in (
                "local", "codex"):
            continue
        if Path(data["repo"]).resolve().is_relative_to(fixtures):
            continue
        saved.append((state_path, data, routing))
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


def menu(cfg, root):
    from .cli import client_for, main as cli_main, planner_for
    root = Path(root)
    while True:
        print("\nVANGUARD — агенты\n1. Новая задача\n2. Продолжить сохранённую работу\n"
              "3. Проверить / загрузить LM Studio\n4. Проверочный пример с реальным локальным агентом\n"
              "5. Проверить вход Codex / ChatGPT\n0. Выход")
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
                result = run([sys.executable, str(root / "tools/demo.py"), "--profile", "lmstudio", "--model", model],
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
                backend = routing["selected"]["backend"]
                argv = ["--config", str(root / "harness.toml"), "resume", str(path.parent),
                        "--profile", "codex" if backend == "codex" else "lmstudio", "--progress"]
                if backend == "codex":
                    codex_account_status(cfg, root, require_chatgpt=True)
                    if routing["selected"].get("model"):
                        argv.extend(["--model", routing["selected"]["model"]])
                else:
                    model = ensure_model(cfg, root, routing["selected"].get("model"))
                    argv.extend(["--model", model])
                code = cli_main(argv)
                print("Продолжение завершилось с кодом", code)
                continue
            if option != "1":
                print("Выберите пункт 0–5.")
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
            engine = input("Исполнитель [1=Codex с ChatGPT Plus, 2=LM Studio]: ").strip() or "1"
            if engine == "1":
                codex_account_status(cfg, root, require_chatgpt=True)
                selected = cfg["profiles"]["codex"]
                model = selected.get("model")
                planner = planner_for(selected, cfg, root, repo)
                worker_profile = "codex"
            elif engine == "2":
                model = ensure_model(cfg, root)
                selected = {**cfg["profiles"]["lmstudio"], "model": model}
                planner = client_for(selected, cfg)
                worker_profile = "lmstudio"
            else:
                raise ValueError("Выберите 1 для Codex или 2 для LM Studio")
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
                                     config_file=root / "harness.toml", worker_profile=worker_profile)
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
    return menu(cfg, root)


if __name__ == "__main__":
    raise SystemExit(main())
