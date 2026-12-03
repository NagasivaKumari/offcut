/**
 * Test-only preload for scripts/tests/lock-integration.test.mjs, loaded with `node --import`.
 *
 * Windows cannot deliver SIGINT or SIGTERM from one process to another's handlers: `process.kill(pid, "SIGTERM")`
 * terminates the process without running them. So the test sends the signal name over the IPC channel, and this
 * preload raises it in-process with `process.emit`, which runs the real handlers of scripts/next-locked.mjs or
 * scripts/e2e.mjs. Nothing in the scripts themselves knows about this file.
 */
process.on("message", (message) => {
  if (message === "SIGINT" || message === "SIGTERM") process.emit(message, message);
});
if (process.channel) process.channel.unref();
