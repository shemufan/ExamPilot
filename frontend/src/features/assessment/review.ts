import type { components } from "../../types/api.generated";

type Schema = components["schemas"];
export const weakThreshold = 60;

export function reviewSummary(
  points: Pick<
    Schema["KnowledgePoint"],
    "id" | "included" | "title" | "sources"
  >[],
  records: Pick<Schema["Mastery"], "knowledgePointId" | "measuredScore">[],
) {
  const included = new Map(
    points.filter((p) => p.included).map((p) => [p.id, p]),
  );
  let measuredCount = 0;
  const weak = records
    .flatMap(({ knowledgePointId, measuredScore }) => {
      const point = included.get(knowledgePointId);
      if (!point || measuredScore === null) return [];
      measuredCount++;
      if (measuredScore >= weakThreshold) return [];
      return [
        {
          id: point.id,
          title: point.title,
          score: measuredScore,
          source: point.sources.find((source) => source.valid),
        },
      ];
    })
    .sort((a, b) => a.score - b.score)
    .slice(0, 3);
  return { measuredCount, weak };
}
