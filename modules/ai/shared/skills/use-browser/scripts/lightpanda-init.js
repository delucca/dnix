// Lightpanda answers a confirm box "no" by itself, and agent-browser then waits for a box that is gone.
(() => {
  const root = () => {
    try { return window.top.document ? window.top : window; } catch { return window; }
  };
  const block = (kind, message) => {
    root().__useBrowserBlocked = `${kind}: ${message}`;
    throw new Error(`use-browser blocked a ${kind} box: ${message}`);
  };
  window.confirm = (message) => block("confirm", message);
  window.prompt = (message) => block("prompt", message);
})();
