import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import modelManifest from '../../config/models.lock.json' with { type: 'json' }
import { makePlayableWebM, PNG_FIXTURE } from './fixtures'

function toolLink(page: Page, name: string) {
    return page.getByRole('navigation', { name: 'Инструменты' }).getByRole('link', { name, exact: true })
}

function promptBox(page: Page) {
    return page.getByRole('textbox', { name: 'Промт', exact: true })
}

async function mockRealApi(page: Page): Promise<unknown[]> {
    const video = await makePlayableWebM(page, 2_100)
    const requests: unknown[] = []
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    page.on('console', (message) => {
        if (message.type() === 'error') {
            errors.push(message.text())
        }
    })
    let jobCount = 0
    let pollCount = 0
    const assetsById = new Map(modelManifest.models.map((asset) => [asset.id, asset]))
    const bundleSnapshot = {
        bundles: modelManifest.bundles.map((bundle) => {
            const assets = bundle.assets.flatMap((assetId) => {
                const asset = assetsById.get(assetId)
                if (asset === undefined) return []
                const shared = modelManifest.bundles.some((other) => other.id !== bundle.id
                    && other.assets.some((otherAssetId) => assetsById.get(otherAssetId)?.target === asset.target))
                return [{ ...asset, format: asset.format ?? 'unknown', status: 'ready', progress: 100,
                    downloadedBytes: asset.bytes, storageBytes: asset.bytes, error: null, shared }]
            })
            const totalBytes = assets.reduce((total, asset) => total + asset.bytes, 0)
            return {
                ...bundle, enabled: bundle.enabled ?? true, blockedReason: bundle.blocked_reason ?? null,
                executionEnabled: bundle.execution_enabled ?? true,
                executionBlockedReason: bundle.execution_blocked_reason ?? null,
                phase: 'ready', assets, totalBytes, readyBytes: totalBytes, pendingBytes: 0,
                downloadProgress: 100, freeDiskBytes: 1_000_000_000_000, diskRequiredBytes: 0,
                diskSufficient: true, canDownload: false, canDelete: true, deleteBlockedReason: null,
                currentMessage: null, error: null,
            }
        }),
        activeDownloadBundleId: null,
        freeDiskBytes: 1_000_000_000_000,
        minimumFreeBytes: 20 * 1024 ** 3,
    }
    const currentJob = () => ({
        id: String(jobCount).padStart(32, '0'), status: 'queued', currentMessage: 'В очереди ComfyUI.',
        progressPercent: null, progressLabel: null, resultUrl: null, filename: 'mocked-model-result.webm', error: null,
    })
    await page.route('**/api/**', async (route) => {
        const path = new URL(route.request().url()).pathname
        if (path === '/api/config') {
            await route.fulfill({ json: { realConnection: true } })
        } else if (path === '/api/model-bundles') {
            await route.fulfill({ json: bundleSnapshot })
        } else if (path === '/api/context-loop/readiness') {
            await route.fulfill({ json: {
                ready: true,
                message: 'Pinned nodes, exact models and queue are ready.',
                missingNodes: [],
                missingModels: [],
            } })
        } else if (path.startsWith('/api/uploads/')) {
            await route.fulfill({ status: 201, json: { id: path.split('/').at(-1) } })
        } else if (path === '/api/jobs') {
            requests.push(route.request().postDataJSON() as unknown)
            jobCount += 1
            pollCount = 0
            await route.fulfill({ status: 202, json: currentJob() })
        } else if (path.endsWith('/output')) {
            await route.fulfill({ contentType: 'video/webm', body: video })
        } else if (path.startsWith('/api/jobs/')) {
            pollCount += 1
            await route.fulfill({ json: pollCount === 1 ? {
                ...currentJob(), status: 'running', currentMessage: 'GPU: measured node progress.',
                progressPercent: 56, progressLabel: 'Узел 1/2: Sampler',
            } : {
                ...currentJob(), status: 'complete', currentMessage: 'Результат сохранён.', progressPercent: 100,
                resultUrl: `/api/jobs/${currentJob().id}/output`,
            } })
        } else {
            await route.abort()
        }
    })
    await page.goto('/')
    await expect(page.getByText('Vast · реальные модели и GPU', { exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Pika H3 Flex', exact: true })).toBeVisible()
    expect(errors).toEqual([])
    return requests
}

async function installModelBundleDownloadMock(page: Page): Promise<string[]> {
    const downloads: string[] = []
    const freeDiskBytes = 1_000_000_000_000
    const assetsById = new Map(modelManifest.models.map((asset) => [asset.id, asset]))
    const bundles = modelManifest.bundles.map((bundle) => {
        const assets = bundle.assets.flatMap((assetId) => {
            const asset = assetsById.get(assetId)
            if (asset === undefined) return []
            const shared = modelManifest.bundles.some((other) => other.id !== bundle.id
                && other.assets.some((otherAssetId) => assetsById.get(otherAssetId)?.target === asset.target))
            return [{ ...asset, format: asset.format ?? 'unknown', status: 'waiting', progress: 0,
                downloadedBytes: 0, storageBytes: 0, error: null, shared }]
        })
        const totalBytes = assets.reduce((total, asset) => total + asset.bytes, 0)
        return {
            ...bundle, enabled: bundle.enabled ?? true, blockedReason: bundle.blocked_reason ?? null,
            executionEnabled: bundle.execution_enabled ?? true,
            executionBlockedReason: bundle.execution_blocked_reason ?? null,
            phase: 'waiting', assets, totalBytes, readyBytes: 0, pendingBytes: totalBytes,
            downloadProgress: 0, freeDiskBytes, diskRequiredBytes: totalBytes,
            diskSufficient: true, canDownload: true, canDelete: false,
            deleteBlockedReason: null, currentMessage: null, error: null,
        }
    })
    const snapshot = {
        bundles,
        activeDownloadBundleId: null,
        freeDiskBytes,
        minimumFreeBytes: 20 * 1024 ** 3,
    }
    await page.route('**/api/**', async (route) => {
        const path = new URL(route.request().url()).pathname
        if (path === '/api/config') {
            await route.fulfill({ json: { realConnection: true } })
        } else if (path === '/api/model-bundles') {
            await route.fulfill({ json: snapshot })
        } else if (path.startsWith('/api/model-bundles/') && route.request().method() === 'POST') {
            downloads.push(`${route.request().method()} ${path}`)
            const bundleId = path.split('/').at(-2)
            const bundle = bundles.find((item) => item.id === bundleId)
            await route.fulfill({ status: 202, json: bundle ?? {} })
        } else if (path === '/api/context-loop/readiness') {
            await route.fulfill({ json: {
                ready: false,
                message: 'Test readiness only.',
                missingNodes: [],
                missingModels: [],
            } })
        } else if (path === '/api/open-h3/readiness') {
            await route.fulfill({ json: {
                ready: false,
                message: 'Test readiness only.',
                missingNodes: [],
                missingModels: [],
                schemaIssues: [],
                licenseIssues: [],
            } })
        } else {
            await route.abort()
        }
    })
    return downloads
}

async function expectRealOutput(page: Page, mode: 'generation' | 'upscale'): Promise<void> {
    const result = page.getByRole('region', { name: mode === 'generation' ? 'Результат генерации' : 'Результат обработки' })
    const video = result.getByLabel('Результат ComfyUI')
    await expect(video).toBeVisible()
    await expect.poll(() => video.evaluate((element: HTMLVideoElement) => element.readyState)).toBeGreaterThanOrEqual(1)
    await expect(result.getByText('Результат модели на GPU', { exact: true })).toBeVisible()
    const download = page.waitForEvent('download')
    await result.getByRole('link', { name: 'Скачать видео' }).click()
    expect((await download).suggestedFilename()).toBe('mocked-model-result.webm')
}

test('H3 Regenerate shows license issues as a warning instead of blocking a ready route', async ({ page }) => {
    await installModelBundleDownloadMock(page)
    await page.route('**/api/open-h3/readiness**', (route) => route.fulfill({ json: {
        ready: true,
        message: 'Route checked.',
        missingNodes: [],
        missingModels: [],
        schemaIssues: [],
        licenseIssues: ['Territory not verified.'],
    } }))
    await page.goto('/')
    await toolLink(page, 'H3 Regenerate').click()
    await page.getByRole('button', { name: 'Проверить', exact: true }).click()
    await expect(page.getByText('Route checked.')).toBeVisible()
    await expect(page.getByText('Не подтверждено для этого маршрута: Territory not verified.')).toBeVisible()
    await expect(page.getByText('Маршрут ещё не готов — смотри проверку в правой колонке.')).toHaveCount(0)
    await expect(page.getByText('Добавь исходное видео MP4.')).toBeVisible()
})

test('downloads only the explicitly selected Context Loop and H3 route bundles', async ({ page }) => {
    const downloads = await installModelBundleDownloadMock(page)
    await page.goto('/')
    await toolLink(page, 'Context Loop').click()
    await page.getByRole('radio', { name: /Ref2V Masked Video Inpaint/ }).check()
    await expect(page.getByRole('region', { name: 'Комплект Context Loop · Ref2V Masked Video Inpaint' })).toBeVisible()
    expect(downloads).toEqual([])
    await page.getByRole('region', { name: 'Комплект Context Loop · Ref2V Masked Video Inpaint' })
        .getByRole('button', { name: 'Загрузить этот комплект' }).click()
    await expect.poll(() => downloads.length).toBe(1)
    expect(downloads[0]).toBe('POST /api/model-bundles/context_loop_ref2v_masked_video_inpaint/download')

    await toolLink(page, 'H3 Regenerate').click()
    await page.getByRole('radio', { name: /Open-H3 IC.*2560×1440/ }).check()
    await expect(page.getByRole('region', { name: 'Комплект H3 Regenerate · Open-H3 IC 2K / 4K' })).toBeVisible()
    expect(downloads).toHaveLength(1)
    await page.getByRole('region', { name: 'Комплект H3 Regenerate · Open-H3 IC 2K / 4K' })
        .getByRole('button', { name: 'Загрузить этот комплект' }).click()
    await expect.poll(() => downloads.length).toBe(2)
    expect(downloads[1]).toBe('POST /api/model-bundles/open_h3_ic/download')
})

test('shows current model download speed and ETA from recent bundle snapshots', async ({ page }) => {
    const bundleId = 'pika_h3_flex_ref2va'
    const bundleSpec = modelManifest.bundles.find((bundle) => bundle.id === bundleId)
    if (bundleSpec === undefined) {
        throw new Error(`Missing test bundle ${bundleId}`)
    }
    const assetsById = new Map(modelManifest.models.map((asset) => [asset.id, asset]))
    const totalBytes = bundleSpec.assets.reduce((total, assetId) => total + (assetsById.get(assetId)?.bytes ?? 0), 0)
    const mebibyte = 1024 ** 2
    let pollCount = 0

    await page.route('**/api/**', async (route) => {
        const path = new URL(route.request().url()).pathname
        if (path === '/api/config') {
            await route.fulfill({ json: { realConnection: true } })
            return
        }
        if (path !== '/api/model-bundles') {
            await route.abort()
            return
        }

        const transferredBytes = Math.min(pollCount * mebibyte, totalBytes - 1)
        pollCount += 1
        const freeDiskBytes = 1_000_000_000_000
        const bundles = modelManifest.bundles.map((bundle) => {
            const isActive = bundle.id === bundleId
            const assets = bundle.assets.flatMap((assetId, index) => {
                const asset = assetsById.get(assetId)
                if (asset === undefined) return []
                const downloadedBytes = isActive && index === 0 ? Math.min(transferredBytes, asset.bytes) : 0
                const status = isActive && index === 0 ? 'downloading' : 'waiting'
                const shared = modelManifest.bundles.some((other) => other.id !== bundle.id
                    && other.assets.some((otherAssetId) => assetsById.get(otherAssetId)?.target === asset.target))
                return [{ ...asset, format: asset.format ?? 'unknown', status,
                    progress: Math.round(downloadedBytes / asset.bytes * 100), downloadedBytes,
                    storageBytes: downloadedBytes, error: null, shared }]
            })
            const bundleBytes = assets.reduce((total, asset) => total + asset.bytes, 0)
            const pendingBytes = isActive ? bundleBytes - transferredBytes : bundleBytes
            return {
                ...bundle, enabled: bundle.enabled ?? true, blockedReason: bundle.blocked_reason ?? null,
                executionEnabled: bundle.execution_enabled ?? true,
                executionBlockedReason: bundle.execution_blocked_reason ?? null,
                phase: isActive ? 'downloading' : 'waiting', assets, totalBytes: bundleBytes,
                readyBytes: 0, pendingBytes,
                downloadProgress: bundleBytes > 0 ? Math.round((bundleBytes - pendingBytes) / bundleBytes * 100) : 0,
                freeDiskBytes, diskRequiredBytes: pendingBytes, diskSufficient: true,
                canDownload: false, canDelete: !isActive,
                deleteBlockedReason: isActive ? 'Download active.' : null,
                currentMessage: isActive ? 'Загружаю тестовый bundle.' : null, error: null,
            }
        })
        await route.fulfill({ json: {
            bundles, activeDownloadBundleId: bundleId, freeDiskBytes,
            minimumFreeBytes: 20 * 1024 ** 3,
        } })
    })

    await page.goto('/')
    const telemetry = page.getByTestId('model-download-telemetry')
    await expect(telemetry).toBeVisible()
    await expect.poll(() => pollCount, { timeout: 10_000 }).toBeGreaterThanOrEqual(10)
    await expect(telemetry).not.toContainText('рассчитывается…')
    await expect(telemetry).toContainText(/Скорость: [\d,]+ (?:КиБ|МиБ)\/с/)
    await expect(telemetry).toContainText(/Осталось: ~\d+ (?:с|мин|ч)/)
})

test('real Pika mode sends prompt, all nine images and video then previews server output', async ({ page }) => {
    const requests = await mockRealApi(page)
    await page.locator('#generation-images').setInputFiles(Array.from({ length: 9 }, (_, index) => ({
        name: `reference-${index + 1}.png`, mimeType: 'image/png', buffer: PNG_FIXTURE,
    })))
    const video = await makePlayableWebM(page, 2_100)
    await page.locator('#generation-video').setInputFiles({ name: 'reference.webm', mimeType: 'video/webm', buffer: video })
    await page.locator('#generation-audios').setInputFiles([
        { name: 'voice.wav', mimeType: 'audio/wav', buffer: Buffer.from('RIFF') },
        { name: 'music.mp3', mimeType: 'audio/mpeg', buffer: Buffer.from('ID3') },
    ])
    await expect(page.getByText('2 / 3', { exact: true })).toBeVisible()
    await promptBox(page).fill('Cinematic <Picture 1> and <Video 1>, preserve subjects.')
    await page.getByLabel('Длительность, секунд').selectOption('192')
    await page.locator('#generation-resolution').selectOption('draft')
    await expect(page.getByText(/H3 создаст ровно 8\.000 с/)).toBeVisible()
    await page.getByRole('button', { name: 'Сгенерировать видео', exact: true }).click()
    await expect(page.getByText('Узел 1/2: Sampler', { exact: true })).toBeVisible()
    await expect(page.getByText('56%', { exact: true })).toBeVisible()
    await expectRealOutput(page, 'generation')
    expect(requests).toHaveLength(1)
    expect(requests[0]).toEqual({
        mode: 'pika', prompt: 'Cinematic <Picture 1> and <Video 1>, preserve subjects.',
        referenceImageIds: Array.from({ length: 9 }, () => expect.any(String) as unknown), referenceVideoId: expect.any(String),
        referenceAudioIds: [expect.any(String) as unknown, expect.any(String) as unknown],
        durationSeconds: 8, resolution: 'draft', seed: expect.any(Number), refImageSize: 'match',
        modelVariant: 'full', realismStrength: null, engine: 'comfyui', draftToFull: false, draftVideoId: null,
    })
    await expect(page.getByText('Mock', { exact: true })).toHaveCount(0)
})

test('real mode sends the RelayVSR scale without other upscale fields', async ({ page }) => {
    const requests = await mockRealApi(page)
    const video = await makePlayableWebM(page)
    await toolLink(page, 'RelayVSR').click()
    await page.locator('#upscale-video').setInputFiles({ name: 'source.webm', mimeType: 'video/webm', buffer: video })
    for (const scale of [2, 4] as const) {
        await page.getByRole('radio', { name: `×${scale} ${scale} раза`, exact: true }).check()
        await page.getByRole('button', { name: `Запустить upscale ×${scale}` }).click()
        await expectRealOutput(page, 'upscale')
        expect(requests.at(-1)).toEqual({ mode: 'relayvsr', videoId: expect.any(String), scale })
    }
})

test('real Pika mode renders with the Tela engine and its own bundle', async ({ page }) => {
    const requests = await mockRealApi(page)
    await page.locator('#generation-images').setInputFiles({ name: 'reference.png', mimeType: 'image/png', buffer: PNG_FIXTURE })
    await expect(page.getByRole('radio', { name: /^ComfyUI/ })).toBeChecked()
    await expect(page.getByRole('heading', { name: 'Опорные кадры' })).toBeVisible()
    await page.getByRole('radio', { name: /^Tela/ }).check()
    await expect(page.getByRole('region', { name: 'Комплект Pika H3 Flex · Ref2VA · Tela' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Опорные кадры' })).toHaveCount(0)
    await expect(page.getByRole('radio', { name: /^Черновик → полный размер/ })).toBeDisabled()
    await promptBox(page).fill('<Picture 1> walks through a garden.')
    await page.getByRole('button', { name: 'Сгенерировать видео', exact: true }).click()
    await expectRealOutput(page, 'generation')
    expect(requests.at(-1)).toEqual(expect.objectContaining({ mode: 'pika', engine: 'tela', modelVariant: 'full' }))
    expect(requests.at(-1)).not.toHaveProperty('guides')
})

test('Tela is locked while ComfyUI-only Pika features are in use', async ({ page }) => {
    await mockRealApi(page)
    await page.getByRole('radio', { name: /^Черновик → полный размер/ }).check()
    await expect(page.getByRole('radio', { name: /^Tela/ })).toBeDisabled()
    await expect(page.getByText('«Черновик → полный размер» работает только в ComfyUI.')).toBeVisible()
})

test('real Pika mode sends the chosen realism LoRA strength', async ({ page }) => {
    const requests = await mockRealApi(page)
    await page.locator('#generation-images').setInputFiles({ name: 'reference.png', mimeType: 'image/png', buffer: PNG_FIXTURE })
    await expect(page.getByRole('radio', { name: /^Выкл/ })).toBeChecked()
    await page.getByRole('radio', { name: /^Средне/ }).check()
    await expect(page.getByText(/автоматически встаёт триггер r34l1sm/)).toBeVisible()
    await promptBox(page).fill('<Picture 1> smiles at the camera.')
    await page.getByRole('button', { name: 'Сгенерировать видео', exact: true }).click()
    await expectRealOutput(page, 'generation')
    expect(requests.at(-1)).toEqual(expect.objectContaining({ mode: 'pika', realismStrength: 0.8, prompt: '<Picture 1> smiles at the camera.' }))
})

test('real Pika mode sends the pruned model variant and checks its own bundle', async ({ page }) => {
    const requests = await mockRealApi(page)
    await page.locator('#generation-images').setInputFiles({ name: 'reference.png', mimeType: 'image/png', buffer: PNG_FIXTURE })
    await page.getByRole('radio', { name: /Облегчённая \(pruned\)/ }).check()
    await expect(page.getByRole('region', { name: 'Комплект Pika H3 Flex · Ref2VA · pruned' })).toBeVisible()
    await promptBox(page).fill('<Picture 1> walks through a garden.')
    await page.getByRole('button', { name: 'Сгенерировать видео', exact: true }).click()
    await expectRealOutput(page, 'generation')
    expect(requests.at(-1)).toEqual(expect.objectContaining({ mode: 'pika', modelVariant: 'pruned' }))
})

test('real mode sends audio references from the Pika tab', async ({ page }) => {
    const requests = await mockRealApi(page)
    await toolLink(page, 'Pika H3 Flex').click()
    await page.locator('#generation-images').setInputFiles({ name: 'reference.png', mimeType: 'image/png', buffer: PNG_FIXTURE })
    await page.locator('#generation-audios').setInputFiles({ name: 'voice.wav', mimeType: 'audio/wav', buffer: Buffer.from('RIFF') })
    await page.locator('#generation-video').setInputFiles({ name: 'motion.webm', mimeType: 'video/webm', buffer: await makePlayableWebM(page, 2_100) })
    await promptBox(page).fill('<Picture 1> speaks with <Audio 1>.')
    await page.getByLabel('Черновик → полный размер').check()
    const refine = page.getByRole('button', { name: 'Поднять разрешение', exact: true })
    await expect(refine).toBeDisabled()
    await page.locator('#pika-draft-video').setInputFiles({ name: 'draft.mp4', mimeType: 'video/mp4', buffer: Buffer.from('fake mp4') })
    await expect(refine).toBeEnabled()
    await refine.click()
    await expectRealOutput(page, 'generation')
    expect(requests).toHaveLength(1)
    expect(requests[0]).toEqual(expect.objectContaining({
        mode: 'pika',
        resolution: 'standard',
        draftToFull: true,
        draftVideoId: expect.any(String) as unknown,
        referenceVideoId: expect.any(String) as unknown,
        referenceAudioIds: [expect.any(String) as unknown],
    }))
    const request = requests[0] as { draftVideoId: string; referenceVideoId: string }
    expect(request.draftVideoId).not.toBe(request.referenceVideoId)
})

test('real Pika mode accepts more than four guide frames and blocks invalid frames', async ({ page }) => {
    const requests = await mockRealApi(page)
    await page.locator('#generation-images').setInputFiles({ name: 'reference.png', mimeType: 'image/png', buffer: PNG_FIXTURE })
    await toolLink(page, 'Pika H3 Flex').click()
    await page.locator('#guide-images').setInputFiles([
        { name: 'first.png', mimeType: 'image/png', buffer: PNG_FIXTURE },
        { name: 'second.png', mimeType: 'image/png', buffer: PNG_FIXTURE },
        { name: 'third.png', mimeType: 'image/png', buffer: PNG_FIXTURE },
        { name: 'fourth.png', mimeType: 'image/png', buffer: PNG_FIXTURE },
        { name: 'fifth.png', mimeType: 'image/png', buffer: PNG_FIXTURE },
    ])
    await expect(page.getByText('5 / 124', { exact: true })).toBeVisible()
    await page.locator('#guide-frame-2').fill('0')
    await expect(page.getByRole('alert').first()).toContainText('одном кадре')
    await promptBox(page).fill('<Picture 1> stands on a table.')
    const run = page.getByRole('button', { name: 'Сгенерировать видео', exact: true })
    await expect(run).toBeDisabled()
    await page.locator('#guide-frame-2').fill('60')
    await expect(run).toBeEnabled()
    await expect(page.getByText('5 / 124', { exact: true })).toBeVisible()
    await expect(run).toBeEnabled()
    await run.click()
    await expectRealOutput(page, 'generation')
    expect(requests.at(-1)).toEqual(expect.objectContaining({
        mode: 'pika',
        guides: [
            { imageId: expect.any(String), frame: 0 },
            { imageId: expect.any(String), frame: 60 },
            { imageId: expect.any(String), frame: 2 },
            { imageId: expect.any(String), frame: 3 },
            { imageId: expect.any(String), frame: 4 },
        ],
    }))
})

test('real mode sends interpolation model and multiplier', async ({ page }) => {
    const requests = await mockRealApi(page)
    const video = await makePlayableWebM(page)
    await toolLink(page, 'Повышение FPS').click()
    await page.locator('#upscale-video').setInputFiles({ name: 'source.webm', mimeType: 'video/webm', buffer: video })
    await page.locator('#interpolation-model').selectOption('film')
    await page.locator('#interpolation-multiplier').selectOption('3')
    await page.getByRole('button', { name: 'Повысить FPS ×3' }).click()
    await expectRealOutput(page, 'upscale')
    expect(requests.at(-1)).toEqual({ mode: 'interpolate', videoId: expect.any(String), model: 'film', multiplier: 3 })
})

test('real Context Loop uploads source, mask and Ref2V image for one ComfyUI job', async ({ page }) => {
    const requests = await mockRealApi(page)
    const video = await makePlayableWebM(page)
    await toolLink(page, 'Context Loop').click()
    await expect(page.getByText('Pinned nodes, exact models and queue are ready.')).toBeVisible()
    await page.getByRole('radio', { name: /Ref2V Masked Video Inpaint/ }).check()
    await page.locator('#context-loop-source').setInputFiles({ name: 'source.webm', mimeType: 'video/webm', buffer: video })
    await page.locator('#context-loop-mask').setInputFiles({ name: 'mask.webm', mimeType: 'video/webm', buffer: video })
    await page.locator('#context-loop-reference').setInputFiles({
        name: 'reference.png', mimeType: 'image/png', buffer: PNG_FIXTURE,
    })
    await page.locator('#context-loop-prompt').fill('Replace the white region with a red lantern')
    await page.getByRole('button', { name: 'Запустить Context Loop' }).click()
    await expect(page.getByRole('region', { name: 'Результат Context Loop' }).getByLabel('Результат ComfyUI')).toBeVisible({ timeout: 20_000 })
    await expect.poll(() => requests.length).toBe(1)
    expect(requests.at(-1)).toEqual(expect.objectContaining({
        mode: 'context_loop',
        workflow: 'ref2v_masked_video_inpaint',
        sourceVideoId: expect.any(String),
        maskVideoId: expect.any(String),
        referenceImageId: expect.any(String),
        prompt: 'Replace the white region with a red lantern',
    }))
})
