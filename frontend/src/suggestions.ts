const BY_TIME: { until: number; ideas: string[] }[] = [
  { until: 5, ideas: ['A light late-night bite', 'Something sweet under ₹150'] },
  { until: 11, ideas: ['Idli or dosa for breakfast', 'A light breakfast under ₹250'] },
  { until: 16, ideas: ['A filling lunch under ₹300', 'Kuch halka lunch, jaldi chahiye'] },
  { until: 19, ideas: ['Evening chaat under ₹150', 'Chai-time snack, kuch teekha'] },
  { until: 24, ideas: ['Dinner for two under ₹600', 'Something spicy in 30 minutes'] },
]

/** Openers that suit the hour, in the visitor's own time zone. */
export function suggestionsFor(hour: number): string[] {
  const slot = BY_TIME.find(({ until }) => hour < until)
  return [...(slot?.ideas ?? []), 'My usual, please']
}
