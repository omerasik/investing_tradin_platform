import type { IChartApi, IPrimitivePaneView, IPriceLine, ISeriesApi, ISeriesPrimitive, Logical, SeriesAttachedParameter, Time } from "lightweight-charts";
import { slotOf, type Drawing } from "../lib/chart-drawings";

export type DrawingLayer = { show: (drawings: Drawing[], times: readonly number[]) => void; color: (color: string) => void };

/** Draws the reader's lines on the candle series. Horizontal lines get a label on the price axis. */
export function attachDrawings(chart: IChartApi, series: ISeriesApi<"Candlestick">, step: number | null, firstColor: string): DrawingLayer {
  let color = firstColor;
  let trends: Extract<Drawing, { kind: "TREND" }>[] = [];
  let slots: readonly number[] = [];
  let levels: IPriceLine[] = [];
  let update: (() => void) | undefined;

  const view: IPrimitivePaneView = {
    zOrder: () => "top",
    renderer: () => ({
      draw: (target) => target.useMediaCoordinateSpace(({ context }) => {
        const at = (point: { time: number; price: string }) => {
          const slot = slotOf(slots, point.time, step);
          const x = slot === null ? null : chart.timeScale().logicalToCoordinate(slot as Logical);
          const y = series.priceToCoordinate(Number(point.price));
          return x === null || y === null ? null : { x, y };
        };
        context.strokeStyle = color; context.fillStyle = color; context.lineWidth = 2;
        for (const trend of trends) {
          const from = at(trend.from); const to = at(trend.to);
          if (!from || !to) continue;
          context.beginPath(); context.moveTo(from.x, from.y); context.lineTo(to.x, to.y); context.stroke();
          for (const end of [from, to]) { context.beginPath(); context.arc(end.x, end.y, 3, 0, 2 * Math.PI); context.fill(); }
        }
      }),
    }),
  };
  const views = [view];
  const primitive: ISeriesPrimitive<Time> = {
    attached: (param: SeriesAttachedParameter<Time>) => { update = param.requestUpdate; },
    detached: () => { update = undefined; },
    paneViews: () => views,
  };
  series.attachPrimitive(primitive);

  return {
    show(drawings, times) {
      slots = times;
      trends = drawings.filter((item) => item.kind === "TREND");
      for (const line of levels) series.removePriceLine(line);
      levels = drawings.filter((item) => item.kind === "LEVEL").map((item) => series.createPriceLine({
        price: Number(item.price), color, lineWidth: 1, lineStyle: 0, axisLabelVisible: true, title: "",
      }));
      update?.();
    },
    color(next) {
      color = next;
      for (const line of levels) line.applyOptions({ color });
      update?.();
    },
  };
}
