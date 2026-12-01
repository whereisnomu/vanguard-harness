import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).parents[1]


def run_node(source: str) -> dict:
    result = subprocess.run(
        ["node", "-e", source], cwd=ROOT, check=True, capture_output=True, text=True
    )
    return json.loads(result.stdout)


def test_keyboard_viewport_and_png_actions_are_bounded():
    result = run_node(
        r'''
        const { validStep } = require("./integrations/fast-browser/actions.cjs");
        const keys = ["Tab", "Shift+Tab", "Enter", "Space", "ArrowUp", "ArrowDown",
          "ArrowLeft", "ArrowRight", "Escape"];
        console.log(JSON.stringify({
          viewport: [
            validStep({action:"viewport", width:320, height:240}),
            validStep({action:"viewport", width:2560, height:1600}),
            validStep({action:"viewport", width:319, height:240}),
            validStep({action:"viewport", width:320, height:1601})
          ],
          keyboard: keys.map(key => validStep({action:"keyboard", key})),
          denied: ["a", "Control+C", "Meta+R"].map(key => validStep({action:"keyboard", key})),
          png: validStep({action:"screenshot", format:"png"}),
          jpegLegacy: validStep({action:"screenshot"})
        }));
        '''
    )
    assert result == {
        "viewport": [True, True, False, False],
        "keyboard": [True] * 9,
        "denied": [False] * 3,
        "png": True,
        "jpegLegacy": True,
    }


def test_png_action_emits_png_through_image_channel():
    result = run_node(
        r'''
        const { BrowserSession } = require("./integrations/fast-browser/browser.cjs");
        const browser = new BrowserSession();
        browser.page = {
          screenshot: async options => Buffer.from(options.type === "png" ? "PNG" : "JPEG"),
          locator: () => ({ariaSnapshot: async () => "ready"})
        };
        browser.batch([{action:"screenshot", format:"png"}]).then(result => {
          console.log(JSON.stringify({mime: result.images[0]?.mimeType,
          payload: result.images[0]?.data, error: result.error ?? null}));
        });
        '''
    )
    assert result == {"mime": "image/png", "payload": "UE5H", "error": None}


def test_keyboard_and_viewport_actions_reach_page_with_bounded_values():
    result = run_node(
        r'''
        const { BrowserSession } = require("./integrations/fast-browser/browser.cjs");
        const calls = [];
        const browser = new BrowserSession();
        browser.page = {
          keyboard: {press: async key => calls.push(["key", key])},
          setViewportSize: async size => calls.push(["viewport", size]),
          locator: () => ({ariaSnapshot: async () => "ready"})
        };
        browser.batch([
          {action:"keyboard", key:"Shift+Tab"},
          {action:"viewport", width:390, height:844}
        ]).then(() => console.log(JSON.stringify(calls)));
        '''
    )
    assert result == [["key", "Shift+Tab"], ["viewport", {"width": 390, "height": 844}]]
