import {test} from 'node:test';
import assert from 'node:assert/strict';
import {lessonExamples,registerLesson} from '../website/lesson-playgrounds.js';

test('lesson registry preserves displayed source and enforces bundled identifiers',()=>{
 const source='\nimport vispy2 as vp\nplot, ax = vp.subplots()\n';
 registerLesson(source,{id:'lesson-unit-test',mode:'vispy2'});
 assert.equal(lessonExamples['lesson-unit-test'].code,source.trim());
 assert.equal(lessonExamples['lesson-unit-test'].mode,'vispy2');
 assert(Object.isFrozen(lessonExamples['lesson-unit-test']));
 assert.throws(()=>registerLesson(source,{id:'lesson-unit-test',mode:'vispy2'}));
 assert.throws(()=>registerLesson(source,{id:'../source',mode:'vispy2'}));
 assert.throws(()=>registerLesson(source,{id:'lesson-other',mode:'arbitrary'}));
 assert.equal(Object.getPrototypeOf(lessonExamples),null);
});
