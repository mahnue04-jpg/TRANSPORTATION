/** Sanitize errors returned to API callers — never leak DB/driver internals. */
export function toClientError(error) {
  const status = Number(error?.status);
  const safeStatus = Number.isFinite(status) && status >= 400 && status < 600 ? status : 500;
  if (error?.expose === true && typeof error?.message === "string" && error.message.trim()) {
    return {
      status: safeStatus >= 400 && safeStatus < 500 ? safeStatus : 400,
      error: String(error.message).slice(0, 200),
    };
  }
  if (safeStatus >= 500) {
    return { status: 500, error: "server_error" };
  }
  return { status: safeStatus, error: "request_failed" };
}

export function exposeError(message, status = 400) {
  const err = new Error(message);
  err.status = status;
  err.expose = true;
  return err;
}
