/**
 * Six-section scaffold from Viggle Remake's examples/prompts (MiniMax-H3 format).
 * Fill every section; <Video 1> is the source clip and <Picture N> the painted references.
 */
export const VIGGLE_PROMPT_TEMPLATE = [
    'subject_definitions:',
    '<Video 1> is the source video for the editing task: <describe the clip>.',
    '<Picture 1> is <describe the target character or object>.',
    '',
    'summary:',
    '<one or two sentences: what changes and what stays>.',
    '',
    'retention_analysis:',
    '<what must stay: motion, camera, timing, soundtrack>.',
    '',
    'detailed_description:',
    '<the target look, frame by frame where it matters>.',
    '',
    'overall_soundscape:',
    '<the source soundtrack, kept as is>.',
    '',
    'non_diegetic_music:',
    '<none, or the music that must stay>.',
].join('\n')
