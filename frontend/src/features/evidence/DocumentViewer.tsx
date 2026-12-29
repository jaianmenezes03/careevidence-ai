import { useEffect, useState } from "react";

import type { PageLocator } from "../../api/proposed/drafts";
import { Button } from "../../shared/ui/Button";
import { openPdf, type PdfFile } from "./pdfDocument";
import { PdfPageView } from "./PdfPageView";

const ZOOMS = [1, 1.5, 2, 3];

interface DocumentViewerProps {
  data: ArrayBuffer;
  title: string;
  /** Mount again, with a "key", to show another citation. */
  cited: PageLocator;
}

/** Default export, so PDF.js is loaded only when a document is opened. */
export default function DocumentViewer({ data, title, cited }: DocumentViewerProps) {
  const [file, setFile] = useState<PdfFile>();
  const [failed, setFailed] = useState(false);
  const [pageNumber, setPageNumber] = useState(cited.page);
  const [zoomIndex, setZoomIndex] = useState(0);
  const zoom = ZOOMS[zoomIndex] ?? 1;

  useEffect(() => {
    let closed = false;
    const task = openPdf(data);
    task.promise.then(
      (opened) => {
        if (!closed) setFile(opened);
      },
      () => {
        if (!closed) setFailed(true);
      },
    );
    return () => {
      closed = true;
      task.close();
    };
  }, [data]);

  if (failed) return <p role="alert">This document could not be shown.</p>;
  if (!file) return <p role="status">Opening the document…</p>;
  if (cited.page > file.pageCount) {
    return <p role="alert">The cited page is not in this document. The citation is unverified.</p>;
  }

  const atStart = pageNumber === 1;
  const atEnd = pageNumber === file.pageCount;
  const smallest = zoomIndex === 0;
  const largest = zoomIndex === ZOOMS.length - 1;

  return (
    <div className="flex flex-col gap-3">
      <div role="group" aria-label="Document controls" className="flex flex-wrap gap-2">
        {/* "aria-disabled" keeps the focus on the button at the last page. */}
        <Button
          aria-disabled={atStart}
          onClick={() => {
            if (!atStart) setPageNumber(pageNumber - 1);
          }}
        >
          Previous page
        </Button>
        <Button
          aria-disabled={atEnd}
          onClick={() => {
            if (!atEnd) setPageNumber(pageNumber + 1);
          }}
        >
          Next page
        </Button>
        <Button
          aria-disabled={smallest}
          onClick={() => {
            if (!smallest) setZoomIndex(zoomIndex - 1);
          }}
        >
          Zoom out
        </Button>
        <Button
          aria-disabled={largest}
          onClick={() => {
            if (!largest) setZoomIndex(zoomIndex + 1);
          }}
        >
          Zoom in
        </Button>
        <Button
          onClick={() => {
            setZoomIndex(0);
          }}
        >
          Fit width
        </Button>
        <Button
          onClick={() => {
            setPageNumber(cited.page);
          }}
        >
          Go to cited page
        </Button>
      </div>
      <p role="status" className="text-secondary">
        Page {pageNumber} of {file.pageCount}, zoom {zoom * 100}%
      </p>
      <PdfPageView
        file={file}
        pageNumber={pageNumber}
        zoom={zoom}
        label={`Page ${String(pageNumber)} of ${title}`}
        box={pageNumber === cited.page ? cited.box : undefined}
      />
    </div>
  );
}
