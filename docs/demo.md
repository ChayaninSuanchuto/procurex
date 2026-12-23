# Demo video script (about 2 minutes)

## Before recording

1. `docker compose up --build --wait`, with Ollama running.
2. Ask one question and throw it away, so the model is already loaded.
3. For the last scene, run `claude` in the repository root and approve the `procurex` MCP server.
4. Record the screen with Cmd+Shift+5 (macOS). Cut the waiting time when editing, and say so on screen.

## Script

| Time | Screen | Say |
|---|---|---|
| 0:00 | README architecture diagram | ProcureX answers questions about procurement data. All data is synthetic, and the model runs locally. |
| 0:15 | Chat: `แผนกไหนใช้จ่ายมากที่สุด และเป็นเงินเท่าไร` | It takes Thai or English. The SQL it ran is shown, so the answer can be checked. |
| 0:40 | Chat: `Which 5 suppliers have the highest spend?` | The SQL passes a guard and runs on a read-only role. |
| 0:55 | Spend page; change the date range | The charts use the same service layer through the REST API. |
| 1:15 | Anomalies page | Rules and an Isolation Forest flag orders for review. A flag is not proof of fraud. |
| 1:35 | Claude Code: `Using procurex, which 5 orders look most suspicious, and why?` | The same tools are exposed to Claude Code over MCP. |
| 1:50 | `evals/results.md` | The local model got 12 of 15 questions right. The failures are listed. |
