export function jsonResult(value: unknown): {
  content: Array<{ type: 'text'; text: string }>;
  structuredContent: Record<string, unknown>;
} {
  const structuredContent =
    value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : { value };

  return {
    content: [{ type: 'text', text: JSON.stringify(value, null, 2) }],
    structuredContent
  };
}
