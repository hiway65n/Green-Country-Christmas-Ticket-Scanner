export function formatTicketInput(raw: string): string {
  const digits = raw.replace(/\D/g, "").slice(0, 7);
  if (digits.length <= 1) return digits;
  if (digits.length <= 3) return `${digits[0]}-${digits.slice(1)}`;
  if (digits.length <= 5) return `${digits[0]}-${digits.slice(1, 3)}-${digits.slice(3)}`;
  return `${digits[0]}-${digits.slice(1, 3)}-${digits.slice(3, 5)}-${digits.slice(5, 7)}`;
}

export function formatUtcTimestamp(iso: string | undefined | null): string {
  if (!iso) return "Never";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
