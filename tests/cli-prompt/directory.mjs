// Only run the project name step. No project files are created.
import { projectName } from './node_modules/create-astro/dist/index.js';
const { prompt } = await import(process.argv[2] === 'candidate'
  ? './source/dist/index.js' : '@astrojs/cli-kit');
const context = { prompt, exit: code => process.exit(code) };
await projectName(context);
if (context.cwd !== './blue' || context.projectName !== 'blue') process.exitCode = 2;
