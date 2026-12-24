const { spawn } = require('node-pty');
const { Terminal } = require('@xterm/headless');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { setTimeout: wait } = require('node:timers/promises');

async function check(cols, mode, scenario) {
  const cwd = fs.mkdtempSync(path.join(os.tmpdir(), 'directory prompt '));
  fs.writeFileSync(path.join(cwd, 'occupied.txt'), 'sample');
  const screen = new Terminal({ cols, rows: 26, allowProposedApi: true });
  const child = spawn(process.execPath, [path.join(__dirname, 'directory.mjs'), mode], {
    name: 'xterm-256color', cols, rows: 26, cwd,
    env: {
      SystemRoot: process.env.SystemRoot || '', PATH: process.env.PATH,
      HOME: cwd, USERPROFILE: cwd, TEMP: cwd, TMP: cwd,
      FORCE_COLOR: '1', TERM: 'xterm-256color', ASTRO_TELEMETRY_DISABLED: '1'
    }
  });
  let stopped = false;
  let code;
  let changes = 0;
  child.onExit(({ exitCode }) => { stopped = true; code = exitCode; });
  screen.onData(input => { if (!stopped) child.write(input); });
  child.onData(data => screen.write(data, () => changes++));
  const read = () => {
    const buffer = screen.buffer.active;
    const lines = Array.from({ length: buffer.length }, (_, i) =>
      buffer.getLine(i).translateToString(true));
    return {
      text: lines.join('').replace(/\s+/g, ''),
      row: buffer.cursorY + buffer.baseY,
    };
  };
  const until = async condition => {
    for (let n = 0; n < 200; n++) {
      if (condition()) return;
      await wait(25);
    }
    throw new Error('timeout');
  };
  const key = async input => {
    const before = changes;
    child.write(input);
    await until(() => changes > before);
    await wait(75);
    return read();
  };
  try {
    await until(() => read().text.includes('Whereshouldwecreateyournewproject?'));
    await key('.');
    const typed = await key('/');
    const error = await key('\r');
    if (!error.text.includes('Directoryisnotempty!')) throw new Error('validation');
    if (scenario === 'twice') await key('\r');
    if (scenario === 'backspace') {
      await key('\x7f');
      await key('/');
    }
    if (scenario === 'delete') {
      await key('\x1b[D');
      await key('\x1b[3~');
      await key('/');
    }
    let drift = 0;
    let clean = true;
    let value = './';
    for (const letter of 'blue') {
      value += letter;
      const next = await key(letter);
      drift = Math.max(drift, Math.abs(next.row - typed.row));
      clean &&= next.text.endsWith(value) && !next.text.includes('Directoryisnotempty!')
        && next.text.split('Whereshould').length === 2;
    }
    child.write('\r');
    await until(() => stopped);
    if (code !== 0 || fs.existsSync(path.join(cwd, 'blue'))) throw new Error('submission');
    return { drift, clean };
  } finally {
    if (!stopped) child.kill();
    screen.dispose();
    fs.rmSync(cwd, { recursive: true, force: true, maxRetries: 4, retryDelay: 200 });
  }
}

async function main() {
  const control = await check(80, 'release', 'append');
  if (!control.drift) throw new Error('baseline');
  console.log('Original prompt drifted by', control.drift, 'rows');
  for (const cols of [80, 48, 36, 31, 24, 18]) {
    for (const scenario of ['append', 'twice', 'backspace', 'delete']) {
      console.log('Testing', cols, scenario);
      const result = await check(cols, 'candidate', scenario);
      if (!result.clean || result.drift) throw new Error('redraw');
    }
  }
  console.log('All 24 directory prompt sessions passed');
}

// Keep all terminal output and machine-specific diagnostics private.
// ConPTY workers can keep the event loop alive after every child has exited.
main().then(
  () => process.exit(0),
  () => { console.error('Terminal verification failed'); process.exit(1); },
);
