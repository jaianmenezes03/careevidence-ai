import { useEffect, useRef, useState } from "react";

import type { PageLocator } from "../../api/evidence";
import type { PdfFile } from "./pdfDocument";

interface PdfPageViewProps {
  file: PdfFile;
  pageNumber: number;
  /** 1 fits the width of the panel. */
  zoom: number;
  label: string;
  /** Cited place, when it is on this page. */
  box: PageLocator["box"] | undefined;
}

const percent = (value: number) => `${String(value * 100)}%`;

/** One page with the cited place marked over it. The document itself is never changed. */
export function PdfPageView({ file, pageNumber, zoom, label, box }: PdfPageViewProps) {
  const panel = useRef<HTMLDivElement>(null);
  const image = useRef<HTMLDivElement>(null);
  const mark = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState<{ pageNumber: number; text: string }>();
  const [failedPage, setFailedPage] = useState<number>();

  useEffect(() => {
    const controller = new AbortController();
    const width = (panel.current?.clientWidth ?? 0) * zoom * window.devicePixelRatio;
    file.renderPage(pageNumber, width, controller.signal).then(
      ({ canvas, text }) => {
        if (controller.signal.aborted) return;
        canvas.className = "block h-auto w-full";
        image.current?.replaceChildren(canvas);
        setFailedPage(undefined);
        setShown({ pageNumber, text });
      },
      () => {
        if (!controller.signal.aborted) setFailedPage(pageNumber);
      },
    );
    return () => {
      controller.abort();
    };
  }, [file, pageNumber, zoom]);

  // While another page is being drawn, the old one must not carry the new mark.
  const ready = shown?.pageNumber === pageNumber && failedPage !== pageNumber;

  useEffect(() => {
    const view = panel.current;
    const target = mark.current;
    if (!ready || !view || !target) return;
    view.scrollTop = target.offsetTop - (view.clientHeight - target.offsetHeight) / 2;
    view.scrollLeft = target.offsetLeft - (view.clientWidth - target.offsetWidth) / 2;
  }, [ready, zoom, box]);

  return (
    <>
      {failedPage === pageNumber && <p role="alert">This page could not be shown.</p>}
      <div
        ref={panel}
        role="region"
        aria-label={label}
        // Without focus, keyboard users could not scroll the page (WCAG 2.1.1).
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
        className="relative max-h-[70vh] min-h-40 overflow-auto border border-line bg-surface-subtle"
      >
        <div className="relative" style={{ width: percent(zoom) }}>
          <div ref={image} aria-hidden className={ready ? "" : "invisible"} />
          {ready && box && (
            <div
              ref={mark}
              data-testid="cited-place"
              className="absolute bg-focus/15 outline-2 outline-offset-2 outline-focus"
              style={{
                left: percent(box[0]),
                top: percent(box[1]),
                width: percent(box[2] - box[0]),
                height: percent(box[3] - box[1]),
              }}
            />
          )}
        </div>
        {ready && (
          <p className="sr-only">{shown.text || "This page is an image without readable text."}</p>
        )}
      </div>
    </>
  );
}
