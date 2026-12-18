// Bundled guide examples only. URL parameters never supply executable source.
const labels = {
  'lesson-first': 'First plot',
  'lesson-lines': 'Lines and points',
  'lesson-panels': 'Several panels',
  'lesson-image': 'Images and color',
  'lesson-errors': 'Error bars',
  'lesson-scene3d': 'Build a scene with VisPy2',
  'lesson-camera': 'Control the camera',
};
export const lessonExamples = Object.create(null);

export function registerLesson(source, { id, mode }) {
  if (!/^lesson-[a-z0-9-]+$/.test(id) || !['matplotlib', 'vispy2'].includes(mode))
    throw new Error('Invalid lesson example');
  const code = source.trim();
  if (Object.hasOwn(lessonExamples, id)) throw new Error('Duplicate lesson example');
  lessonExamples[id] = Object.freeze({ code, mode, label: labels[id] || id });
  return id;
}
