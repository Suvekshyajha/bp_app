// The date text in several tests ("5 Dec", "Mon 1") is the British order, which is what the machine they were
// written on uses by default. Another machine (the Linux runner in CI) defaults to the US order ("Dec 5") and the
// same tests then fail. So when a component asks for a date in "the user's locale" (no locale given), the tests
// answer with en-GB everywhere. The app itself still follows each visitor's own locale: only tests are pinned.
const toLocaleDate = Date.prototype.toLocaleDateString;

Date.prototype.toLocaleDateString = function (locales?: Intl.LocalesArgument, options?: Intl.DateTimeFormatOptions) {
  return toLocaleDate.call(this, locales ?? "en-GB", options);
};

// No test may reach a real server: an app running on this computer would answer, and change what a test sees
globalThis.fetch = () => Promise.reject(new TypeError("No network in tests"));
