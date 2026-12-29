import { getDocument, GlobalWorkerOptions } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

// Our own copy of the worker, from the same build. Nothing comes from another server.
GlobalWorkerOptions.workerSrc = workerUrl;

/** Keeps a very large page from using all the memory of the browser. */
const MAX_PIXELS = 16_000_000;

export interface RenderedPage {
  canvas: HTMLCanvasElement;
  /** The words of the page, for who cannot see the image. Empty for a scan. */
  text: string;
}

export interface PdfFile {
  pageCount: number;
  /** Draws a page as wide as the given number of device pixels. */
  renderPage(pageNumber: number, width: number, signal: AbortSignal): Promise<RenderedPage>;
}

export interface PdfTask {
  promise: Promise<PdfFile>;
  close(): void;
}

/** Only draws the pages: links, forms and scripts of the document stay off. */
export function openPdf(data: ArrayBuffer): PdfTask {
  // PDF.js takes the buffer away from the page, so it gets a copy.
  const task = getDocument({ data: data.slice(0) });
  const promise = task.promise.then((document): PdfFile => ({
    pageCount: document.numPages,
    renderPage: async (pageNumber, width, signal) => {
      const page = await document.getPage(pageNumber);
      signal.throwIfAborted();
      // The viewport already has the rotation of the page.
      const base = page.getViewport({ scale: 1 });
      const largest = Math.sqrt(MAX_PIXELS / (base.width * base.height));
      const viewport = page.getViewport({ scale: Math.min(width / base.width, largest) });
      const canvas = window.document.createElement("canvas");
      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      const rendering = page.render({ canvas, viewport });
      const cancel = () => {
        rendering.cancel();
      };
      signal.addEventListener("abort", cancel, { once: true });
      try {
        await rendering.promise;
      } finally {
        signal.removeEventListener("abort", cancel);
      }
      const { items } = await page.getTextContent();
      const text = items.map((item) => ("str" in item ? item.str : "")).join(" ");
      return { canvas, text };
    },
  }));
  return {
    promise,
    close: () => {
      void task.destroy();
    },
  };
}
