import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import type { CompanyKbConfig } from '../types.js';
import { redactKnownValues, redactSecrets } from '../utils/redaction.js';

type LogLevel = 'debug' | 'info' | 'warn' | 'error';

const LEVELS: Record<LogLevel, number> = {
  debug: 10,
  info: 20,
  warn: 30,
  error: 40
};

export class Logger {
  private readonly level: LogLevel;
  private logFile: string;
  private readonly sensitiveValues: string[];
  private enabled = true;

  constructor(config: CompanyKbConfig, extraSensitiveValues: string[] = []) {
    this.level = config.logging.level;
    this.logFile = config.logging.logFile;
    this.sensitiveValues = extraSensitiveValues;
    this.prepareLogFile();
  }

  debug(message: string, metadata?: Record<string, unknown>): void {
    this.write('debug', message, metadata);
  }

  info(message: string, metadata?: Record<string, unknown>): void {
    this.write('info', message, metadata);
  }

  warn(message: string, metadata?: Record<string, unknown>): void {
    this.write('warn', message, metadata);
  }

  error(message: string, metadata?: Record<string, unknown>): void {
    this.write('error', message, metadata);
  }

  private write(level: LogLevel, message: string, metadata?: Record<string, unknown>): void {
    if (LEVELS[level] < LEVELS[this.level]) return;

    const line = {
      ts: new Date().toISOString(),
      level,
      message,
      ...(metadata ? { metadata } : {})
    };
    const safe = redactKnownValues(redactSecrets(JSON.stringify(line)).text, this.sensitiveValues);
    if (!this.enabled) return;
    try {
      fs.appendFileSync(this.logFile, `${safe}\n`, { encoding: 'utf8', mode: 0o600 });
    } catch {
      this.enabled = false;
    }
  }

  private prepareLogFile(): void {
    try {
      fs.mkdirSync(path.dirname(this.logFile), { recursive: true, mode: 0o700 });
      return;
    } catch {
      this.logFile = path.join(os.tmpdir(), 'company-kb', 'company-kb-mcp.log');
    }

    try {
      fs.mkdirSync(path.dirname(this.logFile), { recursive: true, mode: 0o700 });
    } catch {
      this.enabled = false;
    }
  }
}
