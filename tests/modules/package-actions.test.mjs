import test from 'node:test';
import assert from 'node:assert/strict';
import { packageAction } from '../../gravewright/modules/static/gravewright_modules/package-actions.js';

const pkg = {id: 'review.tools', version: '1.0.0', name: 'Review tools'};

function fixture(answers = {}) {
  const posts = [];
  return {posts, async post(...args) {
    posts.push(args);
    const answer = answers[args[0]];
    return typeof answer === 'function' ? answer(posts) : answer ?? {ok: true};
  }};
}

test('an update sends the release and waits without a time limit', async () => {
  const http = fixture();
  assert.deepEqual(await packageAction(http, pkg, 'update'), {ok: true});
  assert.deepEqual(http.posts, [['/api/module-packages/update', {id: pkg.id, version: pkg.version}, {timeoutMs: null}]]);
});

test('removing a package no table uses sends an empty confirmation', async () => {
  const http = fixture({'/api/module-packages/removal-preview': {tables: []}});
  await packageAction(http, pkg, 'remove');
  assert.deepEqual(http.posts.at(-1), ['/api/module-packages/remove',
    {id: pkg.id, version: pkg.version, confirmedTables: []}, {timeoutMs: null}]);
});

test('a table that started using the package meanwhile asks again', async () => {
  let attempts = 0;
  const http = fixture({
    '/api/module-packages/removal-preview': {tables: []},
    '/api/module-packages/remove': () => {
      if (!attempts++) throw Object.assign(new Error('changed'), {code: 'removal_confirmation_required'});
      return {ok: true};
    },
  });
  assert.deepEqual(await packageAction(http, pkg, 'remove'), {ok: true});
  assert.equal(http.posts.filter(([path]) => path.endsWith('removal-preview')).length, 2);
});
