/** Hands a file to the browser, which saves it under this name. */
export function saveFile(content: ArrayBuffer, type: string, name: string): void {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  // The download has already started when the next task runs.
  setTimeout(() => {
    URL.revokeObjectURL(url);
  });
}
