import type { components } from "./schema";

type Schemas = components["schemas"];

export type Me = Schemas["Me"];
export type Role = Schemas["Role"];
export type Document = Schemas["Document"];
export type DocumentDetail = Schemas["DocumentDetail"];
export type Documents = Schemas["Documents"];
export type DocumentStatus = Schemas["DocumentStatus"];
export type DocumentType = Schemas["DocumentType"];
export type FileKind = Schemas["FileKind"];
export type JobKind = Schemas["JobKind"];
export type Job = Schemas["QueuedJob"];
export type HistoryEvent = Schemas["HistoryEvent"];
export type Issue = Schemas["Issue"];
export type Severity = Schemas["Severity"];
export type Invoice = Schemas["Record"];
export type InvoiceDetail = Schemas["RecordDetail"];
export type ReviewStatus = Schemas["ReviewStatus"];
export type Field = Schemas["RecordField"];
export type FieldName = keyof Schemas["Fields"];
export type FieldStatus = Schemas["FieldStatus"];
export type LineItem = Schemas["LineItem"];
export type NewLine = Schemas["NewLine"];
export type Corrections = Schemas["Corrections"];
export type Decision = Schemas["Decision"]["decision"];
export type Step = Schemas["Step"];
export type Evidence = Schemas["Evidence"];
export type Box = [number, number, number, number];
export type PageSummary = Schemas["PageSummary"];
/** A word on the page and where it is, in fractions of the page's width and height. */
export type Word = [text: string, x0: number, y0: number, x1: number, y1: number];
/** A cell of a sheet by its address, such as "B4", and the text in it. */
export type Cell = [address: string, text: string];
export type PageContent = Omit<Schemas["PageContent"], "words" | "cells"> & {
  words: Word[];
  cells: Cell[];
};
export type Hit = Schemas["Hit"];
export type Comparison = Schemas["Comparison"];
export type ComparisonDetail = Schemas["ComparisonDetail"];
export type ComparedInvoice = Schemas["ComparedInvoice"];
export type Pair = Schemas["Pair"];
export type PairInOrder = Schemas["PairInOrder"];
export type Difference = Schemas["Difference"];
export type PairStatus = Schemas["PairStatus"];
export type Options = Schemas["Options"];
export type Stats = Schemas["Stats"];
export type UploadResult = Schemas["UploadResult"];
