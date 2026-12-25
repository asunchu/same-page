"""Hold a conversation with the Codex installed on this computer, through its app server.

Name it as a model: codex, codex:gpt-6.3-astra, or codex:gpt-6.3-astra:medium. Add +skills to keep your own skills on.
It uses your Codex login, and counts against that plan. It changes nothing in ~/.codex: every setting is passed for one process.
Connected apps, plugins, other tools and web search are off, and the sandbox is read-only, so a test cannot touch your accounts.
"""
import json, os, queue, subprocess, threading, time
from pathlib import Path

SEALED = ["--disable", "plugins", "--disable", "apps", "--disable", "memories", "--disable", "image_generation", "--disable", "browser_use", "--disable", "computer_use",
          "--disable", "multi_agent", "-c", "mcp_servers.node_repl.enabled=false", "-c", "mcp_servers.computer-use.enabled=false", "-c", 'web_search="disabled"', "-c", "project_doc_max_bytes=0"]
trusted, lock = {}, threading.Lock()
q = json.dumps


class Server:
    def __init__(self, args, env, cwd):
        self.p = subprocess.Popen(["codex", "app-server", *args], env=env, cwd=cwd, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.lines, self.n = queue.Queue(), 0
        threading.Thread(target=lambda: ([self.lines.put(l) for l in self.p.stdout], self.lines.put(None)), daemon=True).start()
        self.call("initialize", {"clientInfo": {"name": "same-page-evals", "version": "1"}, "capabilities": {"experimentalApi": True}})
        self.send({"method": "initialized"})

    def send(self, m):
        self.p.stdin.write(json.dumps(m) + "\n"); self.p.stdin.flush()

    def next(self, timeout=300):
        line = self.lines.get(timeout=timeout)
        if line is None:
            raise RuntimeError("codex stopped")
        m = json.loads(line)
        if "id" in m and "method" in m:   # a request for approval: a test never says yes
            self.send({"id": m["id"], "error": {"code": -32000, "message": "not allowed in a test"}})
        return m

    def call(self, method, params):
        self.n += 1
        self.send({"id": self.n, "method": method, "params": params})
        while True:
            m = self.next(60)
            if m.get("id") == self.n and "method" not in m:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m["result"]

    def stop(self):
        self.p.terminate()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()


class Codex:
    def __init__(self, plugin, model, env, cwd, bare):
        name, _, extra = model.partition("+")
        _, name, effort = (name.split(":") + ["", ""])[:3]
        args = list(SEALED)
        if extra != "skills":
            homes = [Path.home() / ".codex" / "skills", Path.home() / ".agents" / "skills"]
            off = [str(f) for h in homes if h.exists() for f in sorted(h.glob("*/SKILL.md"))]
            args += ["-c", "skills.config=[" + ",".join(f"{{path={q(f)},enabled=false}}" for f in off) + "]"]
        if not bare:
            server = str(plugin / "server" / "same_page.py")
            hook = "[{hooks=[{type=\"command\",command=" + q(f'python3 "{server}" hook') + ",timeout=10}]}]"
            shared = ",".join(f"{k}={q(env[k])}" for k in ("SAME_PAGE_DIR", "SAME_PAGE_PORT"))
            args += ["-c", f"mcp_servers.board={{command=\"python3\",args=[{q(server)}],env={{{shared}}}}}", "-c", "hooks.SessionStart=" + hook, "-c", "hooks.UserPromptSubmit=" + hook]
            with lock:   # Codex runs a hook only when its exact text is trusted. Trust ours, for this process only.
                if server not in trusted:
                    s = Server(args, env, cwd)
                    found = s.call("hooks/list", {"cwds": [str(cwd)]})["data"][0]["hooks"]
                    s.stop()
                    trusted[server] = "hooks.state={" + ",".join(f"{q(h['key'])}={{trusted_hash={q(h['currentHash'])}}}" for h in found if server in (h["command"] or "")) + "}"
            args += ["-c", trusted[server]]
        self.s = Server(args, env, cwd)
        self.effort = effort or None
        self.id = self.s.call("thread/start", {"ephemeral": True, "approvalPolicy": "never", "sandbox": "read-only", "cwd": str(cwd), **({"model": name} if name else {})})["thread"]["id"]
        self.cost, self.used = 0, {}

    def say(self, text):
        start = time.time()
        self.s.call("turn/start", {"threadId": self.id, "input": [{"type": "text", "text": text}], **({"effort": self.effort} if self.effort else {})})
        words, drew, drew_at, tools, errors = [], 0, None, [], []
        while True:
            m = self.s.next()
            item, p = m.get("params", {}).get("item") or {}, m.get("params", {})
            if m.get("method") == "item/completed":
                if item["type"] == "agentMessage":
                    words.append(item["text"])
                elif item["type"] == "mcpToolCall":
                    tools.append(item["tool"])
                    if item["tool"] == "draw":
                        if item["status"] != "completed" or item.get("error") or (item.get("result") or {}).get("isError"):
                            errors.append(json.dumps(item.get("error") or item.get("result"))[:300])
                        else:
                            drew += 1; drew_at = drew_at or time.time() - start
                elif item["type"] not in ("userMessage", "reasoning"):
                    tools.append(item["type"])
            elif m.get("method") == "thread/tokenUsage/updated":
                t = p["tokenUsage"]["total"]
                self.used = {"codex": {"inputTokens": t["inputTokens"] - t["cachedInputTokens"], "cacheReadInputTokens": t["cachedInputTokens"], "outputTokens": t["outputTokens"]}}
            elif m.get("method") == "turn/completed":
                if p["turn"]["status"] != "completed":
                    raise RuntimeError(f"turn {p['turn']['status']}: {p['turn'].get('error')}")
                return words, drew, drew_at, tools, errors

    def stop(self):
        self.s.stop()
