import { redactSecrets } from './redaction.js';

export class CompanyKbError extends Error {
  readonly code: string;
  readonly safeDetails?: string;
  readonly suggestedAction?: string;

  constructor(code: string, message: string, options: { safeDetails?: string; suggestedAction?: string; cause?: unknown } = {}) {
    super(message);
    this.name = 'CompanyKbError';
    this.code = code;
    this.safeDetails = options.safeDetails;
    this.suggestedAction = options.suggestedAction;
    if (options.cause) {
      this.cause = options.cause;
    }
  }
}

export function toSafeError(error: unknown): {
  code: string;
  message: string;
  safeDetails?: string;
  suggestedAction?: string;
} {
  if (error instanceof CompanyKbError) {
    return {
      code: error.code,
      message: redactSecrets(error.message).text,
      safeDetails: error.safeDetails ? redactSecrets(error.safeDetails).text : undefined,
      suggestedAction: error.suggestedAction
    };
  }

  const message = error instanceof Error ? error.message : String(error);
  return {
    code: 'UNKNOWN_ERROR',
    message: redactSecrets(message).text
  };
}
