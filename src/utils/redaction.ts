const SECRET_PATTERNS: Array<{ name: string; pattern: RegExp; replacement: string }> = [
  {
    name: 'private-key',
    pattern: /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----/g,
    replacement: '[REDACTED_PRIVATE_KEY]'
  },
  {
    name: 'gitlab-token',
    pattern: /\b(glpat-[A-Za-z0-9_\-]{20,}|glrt-[A-Za-z0-9_\-]{20,}|gloas-[A-Za-z0-9_\-]{20,})\b/g,
    replacement: '[REDACTED_GITLAB_TOKEN]'
  },
  {
    name: 'aws-access-key',
    pattern: /\b(AKIA|ASIA)[A-Z0-9]{16}\b/g,
    replacement: '[REDACTED_AWS_ACCESS_KEY]'
  },
  {
    name: 'bearer-token',
    pattern: /\bBearer\s+[A-Za-z0-9._~+/=-]{20,}/gi,
    replacement: 'Bearer [REDACTED_TOKEN]'
  },
  {
    name: 'password-field',
    pattern: /\b(password|passwd|pwd|token|secret|api[_-]?key)\s*[:=]\s*["']?[^"'\s,}]{8,}/gi,
    replacement: '$1: [REDACTED_SECRET]'
  },
  {
    name: 'connection-string-password',
    pattern: /(postgres|mysql|mongodb)(:\/\/[^:\s]+:)[^@\s]+(@)/gi,
    replacement: '$1$2[REDACTED_PASSWORD]$3'
  }
];

export type RedactionResult = {
  text: string;
  redactionsApplied: boolean;
  kinds: string[];
};

export function redactSecrets(input: string): RedactionResult {
  let text = input;
  const kinds = new Set<string>();
  for (const { name, pattern, replacement } of SECRET_PATTERNS) {
    const before = text;
    text = text.replace(pattern, replacement);
    if (text !== before) kinds.add(name);
  }
  return { text, redactionsApplied: kinds.size > 0, kinds: [...kinds] };
}

export function redactKnownValues(input: string, values: Array<string | undefined | null>): string {
  let text = input;
  for (const value of values) {
    if (!value || value.length < 6) continue;
    text = text.split(value).join('[REDACTED]');
  }
  return redactSecrets(text).text;
}
