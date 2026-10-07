#!/usr/bin/env node
// A second-language producer using only Node built-ins and the installed CLI.
// The default is a read-only preview. Apply requires a fingerprint already reviewed.
import { spawnSync } from 'node:child_process';
import { isAbsolute } from 'node:path';
import { parseArgs } from 'node:util';

class RequestError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

function invalid(message) {
  throw new RequestError('invalid_request', message);
}

function runCLI(executable, stateRoot, argv, input) {
  // One executable and an argument array: report text and IDs never become shell code.
  const child = spawnSync(executable, [...argv, '--state-root', stateRoot, '--json'], {
    input, encoding: 'utf8', shell: false, maxBuffer: 16 * 1024 * 1024,
  });
  if (child.error || child.signal) {
    throw new RequestError('storage_failure', child.error?.message ||
      `installed CLI stopped with signal ${child.signal}`);
  }
  let envelope;
  try {
    envelope = JSON.parse(child.status === 0 ? child.stdout : child.stderr);
  } catch {
    throw new RequestError('internal_error', 'installed CLI did not return a JSON envelope');
  }
  if (child.status !== 0 || !envelope.ok) {
    throw new RequestError(envelope.error?.code || 'internal_error',
      envelope.error?.message || `installed CLI exited ${child.status}`);
  }
  return envelope;
}

function main() {
  let args;
  try {
    args = parseArgs({
      options: {
        'state-root': { type: 'string' }, qualification: { type: 'string' },
        'request-id': { type: 'string' }, reason: { type: 'string' },
        gate: { type: 'string', multiple: true }, all: { type: 'boolean' },
        apply: { type: 'boolean' }, 'expected-preview': { type: 'string' },
        ledgislate: { type: 'string', default: 'ledgislate' },
        help: { type: 'boolean', short: 'h' },
      },
      strict: true, allowPositionals: false,
    }).values;
  } catch (error) {
    invalid(error.message);
  }
  if (args.help) {
    console.log('Usage: node make_reset_batch.mjs --state-root ABS --qualification ID ' +
      '--request-id ID (--gate G ... | --all) --reason TEXT ' +
      '[--apply --expected-preview FINGERPRINT] [--ledgislate EXECUTABLE]');
    return;
  }
  for (const key of ['state-root', 'qualification', 'request-id', 'reason', 'ledgislate']) {
    if (!args[key]?.trim()) invalid(`--${key} is required and nonblank`);
  }
  if (!isAbsolute(args['state-root'])) invalid('--state-root must be absolute');
  if (Boolean(args.all) === Boolean(args.gate?.length)) {
    invalid('choose exactly one of --all or repeated --gate');
  }
  if (args.apply && !args['expected-preview']) {
    invalid('--apply requires --expected-preview from a prior dry run');
  }
  if (args['expected-preview'] !== undefined && !args.apply) {
    invalid('--expected-preview requires --apply');
  }
  if (args.gate && (new Set(args.gate).size !== args.gate.length ||
      args.gate.some(gate => !gate.trim() || /[?*]/u.test(gate)))) {
    invalid('--gate requires unique exact nonblank IDs, without wildcards');
  }

  const resolved = runCLI(args.ledgislate, args['state-root'], [
    'request', 'resolve', '--qualification', args.qualification, '--select', 'all',
    '--reason', args.reason, '--request-id', args['request-id'], '--granular',
  ]).result.request;
  if (!resolved.operations.length) invalid('qualification has no gates to reset');
  const available = resolved.operations[0].gates;
  const gates = args.all ? available : args.gate;
  if (gates.some(gate => !available.includes(gate))) invalid('unknown --gate in qualification');
  const expected = resolved.expected[args.qualification];
  // Keep the resolver's complete read set, including every consumed prerequisite.
  // This deliberately refuses even a disjoint gate change between inspection and apply.
  const request = {
    schema: 1, request_id: args['request-id'], expected: { [args.qualification]: expected },
    operations: [{
      op: 'reset', qualification: args.qualification, gates, reason: args.reason,
      expected_epochs: Object.fromEntries(gates.map(gate => [gate, expected.gates[gate].epoch])),
    }],
  };
  const body = JSON.stringify(request);
  const reviewed = runCLI(args.ledgislate, args['state-root'],
    ['apply', '--request', '-', '--preview'], body).result;
  const preview = {
    fingerprint: reviewed.fingerprint, effects: reviewed.effects, readiness: reviewed.readiness,
  };
  const output = { schema: 1, request, preview };
  if (args.apply) {
    if (preview.fingerprint !== args['expected-preview']) {
      throw new RequestError('conflict', 'reviewed preview changed; inspect a new dry run before applying');
    }
    const applied = runCLI(args.ledgislate, args['state-root'],
      ['apply', '--request', '-', '--expected-preview', args['expected-preview']], body);
    output.receipt = {
      request_id: applied.result.request_id, state: applied.result.state,
      generation: applied.publication.generation, sequence: applied.publication.sequence,
      fingerprint: applied.result.fingerprint, effects: applied.result.effects,
      bindings: applied.result.bindings,
    };
  }
  console.log(JSON.stringify(output, null, 2));
}

try {
  main();
} catch (error) {
  const code = error instanceof RequestError ? error.code : 'internal_error';
  console.error(JSON.stringify({ schema: 1, error: { code, message: error.message } }));
  process.exitCode = ['invalid_request', 'conflict', 'not_ready', 'unsupported_capability'].includes(code) ? 2 : 3;
}
