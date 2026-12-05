// Saving a turn waits for its lookup, which the server caps at 18 seconds (LOOKUP_SECONDS in server/app.py).
const REQUEST_TIMEOUT_MS = 23000;

export async function request(path, { token, body, supportKey } = {}) {
  const headers = token ? { Authorization: 'Bearer ' + token } : {};
  if (supportKey) headers['X-Support-Key'] = supportKey;
  if (body) headers['Content-Type'] = 'application/json';
  const response = await fetch('/api' + path, {
    method: body ? 'POST' : 'GET', headers, body: body && JSON.stringify(body),
    cache: 'no-store', signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const problem = new Error(typeof data.detail === 'string' ? data.detail : 'The request failed. Try again.');
    problem.status = response.status;
    throw problem;
  }
  return response.json();
}
