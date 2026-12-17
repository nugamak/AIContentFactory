/** Generate editorial workflow cards for design review without reading any account or contacting a provider.
 * Run with Node 24, as used for existing TypeScript checks.
 */
import { recipeCard, recipes, sourceCard } from "../../frontend/src/creative/recipes.ts";

const catalog = {};
for (const language of ["ru","en"]) {
  const t = (ru,en) => language === "ru" ? ru : en;
  catalog[language] = [...recipes(t).map(r=>recipeCard(r,t)), sourceCard(t)];
}
process.stdout.write(JSON.stringify({schema:"kadrdeck.editorial-cards.v1", catalog}, null, 2)+"\n");
