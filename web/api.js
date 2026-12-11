export const token = document.querySelector('meta[name="token"]').content;

export async function request(path, method = "GET", body = undefined) {
  let response;
  try {
    response = await fetch(path, { method, headers: { "X-Token": token }, body: body && JSON.stringify(body) });
  } catch {
    throw new Error("Программа закрыта. Запустите её снова.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}
