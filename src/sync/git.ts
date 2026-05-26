import { spawn } from 'node:child_process';
import { CompanyKbError } from '../utils/errors.js';

export async function runGit(args: string[], options: { cwd?: string; env?: NodeJS.ProcessEnv; timeoutMs?: number } = {}): Promise<string> {
  return new Promise((resolve, reject) => {
    const child = spawn('git', args, {
      cwd: options.cwd,
      env: options.env ?? process.env,
      stdio: ['ignore', 'pipe', 'pipe']
    });

    let stdout = '';
    let stderr = '';
    const timer = setTimeout(() => {
      child.kill('SIGTERM');
      reject(
        new CompanyKbError('GIT_TIMEOUT', 'Git command timed out.', {
          safeDetails: `git ${safeGitArgs(args)}`
        })
      );
    }, options.timeoutMs ?? 120000);

    child.stdout.on('data', chunk => {
      stdout += chunk.toString();
    });
    child.stderr.on('data', chunk => {
      stderr += chunk.toString();
    });
    child.on('error', error => {
      clearTimeout(timer);
      reject(
        new CompanyKbError('GIT_COMMAND_FAILED', 'Failed to start git command.', {
          safeDetails: error.message,
          suggestedAction: 'Install git and ensure it is available on PATH.'
        })
      );
    });
    child.on('close', code => {
      clearTimeout(timer);
      if (code === 0) {
        resolve(stdout.trim());
        return;
      }
      reject(
        new CompanyKbError('GIT_COMMAND_FAILED', 'Git command failed.', {
          safeDetails: `git ${safeGitArgs(args)} exited ${code}: ${stderr.trim().slice(0, 1000)}`
        })
      );
    });
  });
}

export async function gitAvailable(): Promise<boolean> {
  try {
    await runGit(['--version'], { timeoutMs: 10000 });
    return true;
  } catch {
    return false;
  }
}

function safeGitArgs(args: string[]): string {
  return args.map(arg => (arg.length > 160 ? `${arg.slice(0, 157)}...` : arg)).join(' ');
}
