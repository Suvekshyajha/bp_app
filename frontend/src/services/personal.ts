// Small personal touches, worked out from the user's own name and clock: nothing is stored or sent

// "Good morning, Asha." by the hour on the user's device. Without a name it is only the greeting.
export function greetingFor(name: string, now: Date): string {
  const hour = now.getHours();
  const hello = hour >= 5 && hour < 12 ? "Good morning" : hour >= 12 && hour < 17 ? "Good afternoon" : hour >= 17 && hour < 22 ? "Good evening" : "Hello";
  const first = name.trim().split(/\s+/)[0];

  return first ? `${hello}, ${first.charAt(0).toUpperCase() + first.slice(1)}.` : `${hello}.`;
}

// The same name always gets the same colour (0 to 359 on the colour wheel)
export function hueOf(name: string): number {
  let sum = 0;

  for (const letter of name.trim().toLowerCase()) sum = (sum * 31 + (letter.codePointAt(0) ?? 0)) % 360_007;

  return sum % 360;
}
