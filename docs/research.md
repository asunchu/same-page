# Research notes

Written before the plugin was built, and checked on 24 December 2026. "The prototype" here means the first board, a small Python page. The plugin has replaced it, and it has been removed.

## Two separate problems

Starting reliably and lasting between turns need different solutions. No single form solves both.

| Form | Starts without being asked | Lasts and evolves | Agent sees your edits | Works across agents | Effort |
| --- | --- | --- | --- | --- | --- |
| Skill | Sometimes. The model decides. | No, unless it maintains a file | No | Good. It is an open format. | Small |
| MCP drawing tool | Sometimes. The model decides. | Only if the server stores the picture | Yes, in its next result | **Best** | Medium |
| Hook or plugin | **Yes, where supported** | No | Yes, if something records them | Weak. Each agent differs. | Small for each agent |
| Side page alone | No | **Yes** | No | Good. It is only a web page. | Medium |
| Standalone voice app | **Yes** | **Yes** | **Yes** | None. It replaces your agent. | Large |
| **Stored board, page, commands or MCP server, and thin adapters** | **Yes, where hooks exist** | **Yes** | **Yes** | **Best** | Medium |

On speed: a small map change should appear faster than a newly written page. That is my judgment. I measured nothing.

## Working with many agents

**“Every agent” is not achievable. “Most coding agents, at two levels of quality” is.**

The plan is one core everywhere: a stored board, a local page, and one MCP server. The prototype has commands instead of an MCP server so far. Every tool result would also report your recent edits, so the core would never depend on hooks. An adapter then adds automatic starting where the agent allows it.

| Agent | Can use the MCP server | Can be prompted on every message | Expected result |
| --- | --- | --- | --- |
| Claude Code | [Yes](https://code.claude.com/docs/en/mcp.md) | [Yes](https://code.claude.com/docs/en/hooks.md#userpromptsubmit) | Full |
| Codex | [Yes](https://learn.chatgpt.com/docs/extend/mcp.md) | [Yes](https://learn.chatgpt.com/docs/hooks.md) | Full |
| Gemini CLI | [Yes](https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md) | [Yes](https://github.com/google-gemini/gemini-cli/blob/main/docs/hooks/reference.md) | Full |
| Cursor (its documentation address now opens Grok Build pages) | [Yes](https://docs.grok.com/build/agents-window/mcp.md) | [No. It can add text at the start of a session only.](https://docs.grok.com/build/agents-window/hooks.md) | Partial |
| GitHub Copilot | [Yes, in VS Code](https://code.visualstudio.com/docs/agent-customization/mcp-servers.md) | [No. Output from this hook is dropped. The start of a session works.](https://docs.github.com/en/copilot/reference/hooks-reference) | Partial |
| OpenCode | [Yes](https://opencode.ai/docs/mcp-servers.md) | Not confirmed. [Plugins can add hooks.](https://opencode.ai/docs/build/plugins.md) | At least partial |
| ChatGPT | [Yes, by web address or secure tunnel](https://developers.openai.com/api/docs/guides/custom-mcp-server.md) | Not confirmed | Partial, with extra setup |
| Your own voice agent | Yes, if you connect it | Yes, because you control it | Full, with your own work |

“Partial” means that the agent gets standing instructions and may still forget to draw.

It cannot work where an agent accepts no outside tools. A phone or web agent also cannot open a page that exists only on your computer.

Voice adds more limits:

- [Claude Code voice calls](https://code.claude.com/docs/en/desktop.md#talk-to-claude-in-a-voice-call) pass your requests to the session. I could not confirm that hooks run for them.
- [ChatGPT Voice](https://learn.chatgpt.com/docs/features/voice.md) can work with Codex tasks on the desktop. I could not confirm that hooks run there either.

## What the existing skills lack

- **`show-me`:** one local copy is set so that the agent cannot start it. The plugin copy lacks that setting. Neither description says when to use it.
- **`explain`:** it produces one finished explanation for each request. It keeps no map between turns.
- **Both** rely on the model choosing them. Codex makes this weaker: since version 0.176.0, its command-line tool lists only skill [names and locations](https://learn.chatgpt.com/docs/build-skills.md) by default. The computer used for this work had 0.178.0.
- **App tools:** inline widgets are drawn once per call. Artifacts [update in place](https://code.claude.com/docs/en/artifacts.md), but they are published to claude.ai. The browser pane can show a local map, but stores nothing itself.

## Licence

**I recommend MIT.** It is short, widely understood, and easy for others to reuse. Choose Apache 2.0 instead if you want an explicit patent grant.

| Possible building block | Licence | Use it? |
| --- | --- | --- |
| [Excalidraw](https://github.com/excalidraw/excalidraw) and [Excalidraw MCP](https://github.com/yctimlin/mcp_excalidraw) | MIT | Yes, for free sketching |
| [MCP TypeScript SDK](https://github.com/modelcontextprotocol/typescript-sdk) | Moving from MIT to Apache 2.0 | Yes. Keep its notices. |
| [tldraw](https://github.com/tldraw/tldraw) | [Its own licence](https://github.com/tldraw/tldraw/blob/main/LICENSE.md) | No. Production use is not allowed without another licence. |

There was no licence file when this was written.
