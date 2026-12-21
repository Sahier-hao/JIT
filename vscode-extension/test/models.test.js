const { test } = require('node:test')
const assert = require('node:assert/strict')
const { modelChoices, groupModels, parseModelList, parseModelListOutput, recommendedModels } = require('../out/models.js')

function payload() {
  return {
    format: 'jit-pr-check-models-v1',
    models: [
      {
        modelId: 'model-a', name: '逻辑回归', method: 'logistic-regression-l2-v1',
        featureSchema: 'kamei14-git-v2', isDefault: true, runId: 'run-a',
      },
      {
        modelId: 'model-b', name: '随机森林', method: 'random-forest-v1',
        featureSchema: 'kamei14-git-v1', isDefault: false, runId: 'run-b',
      },
    ],
  }
}

test('parses only the declared CLI model list contract', () => {
  const models = parseModelList(payload())
  assert.equal(models.length, 2)
  assert.equal(models[0].modelId, 'model-a')
  assert.equal(models[0].featureSchema, 'kamei14-git-v2')
  assert.throws(() => parseModelList({ ...payload(), format: 'other' }), /受支持/)
  assert.throws(() => parseModelListOutput('{bad'), /有效 JSON/)
})

test('rejects duplicate model IDs and incomplete identity', () => {
  const duplicate = payload()
  duplicate.models[1].modelId = duplicate.models[0].modelId
  assert.throws(() => parseModelList(duplicate), /重复/)
  const missingRun = payload()
  missingRun.models[0].runId = ''
  assert.throws(() => parseModelList(missingRun), /runId/)
})

test('builds visible default and current markers without inventing models', () => {
  const choices = modelChoices(parseModelList(payload()), 'model-a')
  assert.match(choices[0].label, /默认/)
  assert.match(choices[0].label, /当前/)
  assert.match(choices[0].description, /logistic-regression-l2-v1/)
  assert.match(choices[0].detail, /model-a/)
  assert.equal(choices.length, 2)
})

function repeatedPayload() {
  return {
    format: 'jit-pr-check-models-v1',
    models: [
      { modelId: 'mlp-a', name: '深度 · MLP · v2', method: 'mlp-v1', featureSchema: 'kamei14-git-v2', isDefault: false, runId: 'run-mlp-a' },
      { modelId: 'mlp-b', name: '深度 · MLP · v2', method: 'mlp-v1', featureSchema: 'kamei14-git-v2', isDefault: false, runId: 'run-mlp-b' },
      { modelId: 'lr-v1', name: '逻辑回归 · v1', method: 'logistic-regression-l2-v1', featureSchema: 'kamei14-git-v1', isDefault: false, runId: 'run-lr-v1' },
      { modelId: 'lr-v2', name: '逻辑回归 · v2', method: 'logistic-regression-l2-v1', featureSchema: 'kamei14-git-v2', isDefault: false, runId: 'run-lr-v2' },
      { modelId: 'rf-default', name: '随机森林 · v2', method: 'random-forest-v1', featureSchema: 'kamei14-git-v2', isDefault: true, runId: 'run-rf' },
    ],
  }
}

test('recommends current and default models plus one representative per method', () => {
  const models = parseModelList(repeatedPayload())
  const recommended = recommendedModels(models, 'mlp-b')
  assert.equal(recommended.current.modelId, 'mlp-b')
  assert.equal(recommended.currentUnavailable, false)
  assert.equal(recommended.total, 5)
  assert.deepEqual(recommended.models.map(item => item.modelId), ['mlp-b', 'rf-default', 'lr-v2'])
  assert.equal(new Set(recommended.models.map(item => item.modelId)).size, recommended.models.length)
  for (const item of recommended.models) {
    const real = models.find(model => model.modelId === item.modelId)
    assert.ok(real)
    assert.equal(item.runId, real.runId)
  }
})

test('never invents or replaces an unavailable current model', () => {
  const models = parseModelList(repeatedPayload())
  const recommended = recommendedModels(models, 'missing-model')
  assert.equal(recommended.current, null)
  assert.equal(recommended.currentUnavailable, true)
  assert.equal(recommended.models.some(item => item.modelId === 'missing-model'), false)
  assert.ok(recommended.models.every(item => models.some(real => real.modelId === item.modelId)))
  assert.equal(recommended.models.find(item => item.modelId === 'rf-default').isDefault, true)
})

test('groups same-name training runs without losing model or run identity', () => {
  const models = parseModelList(repeatedPayload())
  const groups = groupModels(models, 'mlp-b')
  const mlp = groups.find(group => group.method === 'mlp-v1')
  assert.equal(mlp.models.length, 2)
  assert.equal(mlp.models[0].modelId, 'mlp-b')
  assert.deepEqual(mlp.models.map(item => item.runId), ['run-mlp-b', 'run-mlp-a'])
  assert.match(mlp.label, /深度 · MLP · v2/)
  assert.equal(groups.length, 4)
  assert.equal(models.length, 5)
})
