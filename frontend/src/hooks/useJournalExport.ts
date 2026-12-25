import { useState } from "react";
import {
  canDrawInPdf, downloadPdf, downloadText, fetchAllEntries, printHtml, toMarkdown, toPdf, toPrintHtml,
} from "../services/journalExport";
import { localDate, readableDate } from "../services/journalText";

// All entries (of the space) as a Markdown or PDF file
export function useJournalExport(active: string | null, signedOut: (failure: unknown) => boolean) {
  const [exporting, setExporting] = useState<{ done: number; total: number } | null>(null);
  const [exportProblem, setExportProblem] = useState<string | null>(null);

  const exportAll = async (kind: "markdown" | "pdf") => {
    if (exporting) return;

    setExporting({ done: 0, total: 0 });
    setExportProblem(null);

    try {
      const entries = await fetchAllEntries((done, total) => setExporting({ done, total }), active);
      const today = localDate(new Date());

      if (kind === "markdown") downloadText("journal-" + today + ".md", toMarkdown(entries, readableDate(today)));
      else if (canDrawInPdf(entries)) downloadPdf("journal-" + today + ".pdf", await toPdf(entries, readableDate(today)));
      else {
        // A PDF file cannot draw every script (Nepali, emoji): the browser prints those instead
        printHtml(toPrintHtml(entries, readableDate(today)));
        setExportProblem("Some entries use letters a PDF file cannot show, so the print window opened. Choose Save as PDF there.");
      }
    } catch (failure) {
      if (!signedOut(failure)) setExportProblem("The export did not finish. Please try again.");
    } finally {
      setExporting(null);
    }
  };

  return { exporting, exportProblem, exportAll };
}
