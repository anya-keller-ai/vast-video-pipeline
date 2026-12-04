import { isRecord, requestJson } from '../../platform/http'

export interface RuntimeConfig {
    realConnection: boolean
}

export async function getRuntimeConfig(signal: AbortSignal): Promise<RuntimeConfig> {
    const data = await requestJson('/api/config', signal)
    if (!isRecord(data) || typeof data.realConnection !== 'boolean') {
        throw new Error('Backend не вернул корректный REAL_CONNECTION.')
    }
    return { realConnection: data.realConnection }
}
