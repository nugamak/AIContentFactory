import test from "node:test";
import assert from "node:assert/strict";
import { phraseHits } from "../src/review/phraseHits.ts";

const timed = text => text.split(" ").map((word,i)=>({
  index:100+i, text:word, start_us:i*500000, end_us:i*500000+410000,
}));

test("RU/EN exact phrase on original words, punctuation, repeated occurrences and Unicode", () => {
  for (const [words,query] of [["Всё, уже хорошо. Все уже хорошо. ВСЁ уже!", "все\u0308 уже"],
                              ["Look, right here. Lookalike right here! LOOK right", "look right"]]) {
    const rows=timed(words);
    assert.deepEqual(phraseHits(rows,query).map(h=>[h.first.index,h.last.index,h.timing]),
      [[100,101,"continuous"],[106,107,"continuous"]]);
    assert.deepEqual(phraseHits(rows,"..."),[]);
  }
  assert.equal(phraseHits(timed("film film film"),"film film").length,2);
  assert.equal(phraseHits(timed("the film-maker spoke"),"maker spoke").length,0);
  assert.equal(phraseHits(timed("the film-maker spoke"),"film maker spoke").length,1);
});

test("Do not bridge unloaded words, an empty token, or infer timing from silence", () => {
  const words=timed("А вот и ответ");
  assert.deepEqual(phraseHits([words[0],words[2]],"А и"),[]);
  assert.deepEqual(phraseHits([words[0],{...words[1],text:"…"},words[2]],"А и"),[]);
  assert.deepEqual(phraseHits([],"music"),[]);
  const pair=timed("quiet voice");
  const check=(start_us,end_us)=>phraseHits([pair[0],{...pair[1],start_us,end_us}],"quiet voice")[0].timing;
  assert.equal(check(910000,1400000),"gap");
  assert.equal(check(909999,1400000),"continuous");
  assert.equal(check(300000,600000),"overlap");
  assert.equal(check(510000,510000),"unavailable");
});

test("Search long transcripts by actual word index without joining unrelated turns", () => {
  const words=timed("слово ".repeat(6000)+"всё закончилось");
  assert.equal(phraseHits(words,"всё закончилось")[0].first.index,6100);
  assert.deepEqual(phraseHits(words,"слово закончилось"),[]);
});
