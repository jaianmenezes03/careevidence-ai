import type { Estimate } from "../../api/proposed/evaluationComparison";
import { placeOf } from "./intervalScale";

/** A picture only. The same cell has the three numbers as text. */
export function IntervalDrawing({ estimate, limit }: { estimate: Estimate; limit: number }) {
  const place = (value: number) => `${String(placeOf(value, limit))}%`;
  const { gain, low, high } = estimate;
  return (
    <svg aria-hidden data-testid="interval" className="my-2 block h-5 w-full">
      <line x1="50%" x2="50%" y1="0" y2="20" className="stroke-control" strokeDasharray="3 2" />
      <line
        x1={place(low)}
        x2={place(high)}
        y1="10"
        y2="10"
        className="stroke-forest"
        strokeWidth="2"
      />
      {[low, high].map((end, index) => (
        <line
          key={index === 0 ? "low" : "high"}
          x1={place(end)}
          x2={place(end)}
          y1="5"
          y2="15"
          className="stroke-forest"
          strokeWidth="2"
        />
      ))}
      <circle cx={place(gain)} cy="10" r="4" className="fill-forest" />
    </svg>
  );
}
