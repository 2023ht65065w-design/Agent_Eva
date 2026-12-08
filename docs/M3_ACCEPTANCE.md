# M3 acceptance — Local AI runtime

## Implemented in this package
- [x] Ollama-compatible local runtime adapter using Python standard library HTTP.
- [x] Configurable runtime URL (`AGENT_EVA_OLLAMA_URL`) and default model (`AGENT_EVA_MODEL`).
- [x] Authenticated runtime status and prompt-generation endpoints.
- [x] Installed-model validation before inference.
- [x] Additive SQLite singleton global inference lease with expiry and fencing token.
- [x] Concurrent inference rejection (HTTP 409); no parallel inference through the Agent_Eva API.
- [x] Dashboard local runtime status and sequential policy display.
- [x] No cloud fallback, arbitrary tools, shell execution or source modification.

## Development verification
- [ ] Server unit/API tests
- [ ] Worker regression tests
- [ ] VS Code extension regression tests
- [ ] Python compilation and package build
- [ ] Dashboard JavaScript syntax check

## Hardware/live verification (pending)
- [ ] Install/configure local model runtime on HP Ubuntu and record CPU/RAM use.
- [ ] Install/configure local model runtime on Alienware and verify NVIDIA GPU/VRAM use.
- [ ] Compare the same model and prompt on both machines, recording model, quantization, tokens/sec, latency, RAM and VRAM.
- [ ] Verify the HP server can reach the selected runtime endpoint over the private LAN.
- [ ] Verify a second simultaneous inference request is rejected while the first is running.
- [ ] Verify lease recovery after a simulated abandoned lease/server restart.

M3 is not accepted until the software regression tests and at least one real local inference test pass. Hardware placement is not finalized until both machines are benchmarked.
