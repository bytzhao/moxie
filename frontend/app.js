// Shared by all three pages. The current passage and result live in sessionStorage,
// so refreshing a page doesn't lose them (or cost another generated passage).

const store = {
  get: (key) => JSON.parse(sessionStorage.getItem(key)),
  set: (key, value) => sessionStorage.setItem(key, JSON.stringify(value)),
  remove: (key) => sessionStorage.removeItem(key),
};

// POSTs JSON. Throws an Error with a readable message (and .status) on failure.
async function postJson(url, body) {
  let response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Can't reach the Moxie server. Is it still running?");
  }

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : null;
    const error = new Error(detail ?? "Something went wrong. Check the server log.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// "hao3" -> "hǎo", for display only. Returns the input unchanged if it can't carry a
// mark: a skip, a number that isn't a tone, or no vowel.
function toneMarks(syllable) {
  const [, typed, tone] = syllable.match(/^(.+)([0-4])$/) ?? [];
  if (!typed) return syllable;
  const letters = typed.replace(/^([nl])v/, "$1ü");  // the server stores a typed ü as v
  if (letters === "r") return letters;  // 儿 as r0
  // the mark goes on a or e, else the o of ou, else the last vowel
  const at = [/[ae]/, /ou/, /[iouü](?!.*[iouü])/]
    .map((rule) => letters.search(rule)).find((index) => index >= 0);
  if (at === undefined) return syllable;
  const mark = ["", "\u0304", "\u0301", "\u030c", "\u0300"][tone];
  return (letters.slice(0, at + 1) + mark + letters.slice(at + 1)).normalize("NFC");
}
