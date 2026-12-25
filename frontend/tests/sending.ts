import { act } from "@testing-library/react";
import { beforeEach, vi } from "vitest";
import type { UploadResult } from "../src/lib/api/types";

/** Stands in for the browser's own way of sending files, which can say how far it has come. */
export class Sending {
  static all: Sending[] = [];
  upload: { onprogress?: (event: { loaded: number }) => void } = {};
  onload?: () => void;
  onerror?: () => void;
  status = 0;
  response: unknown = null;
  address = "";
  files: string[] = [];

  open(_method: string, address: string) {
    this.address = address;
  }
  send(form: FormData) {
    this.files = form.getAll("files").map((file) => (file as File).name);
    Sending.all.push(this);
  }
  comesTo(bytes: number) {
    act(() => this.upload.onprogress?.({ loaded: bytes }));
  }
  answer(status: number, results: Partial<UploadResult>[]) {
    this.status = status;
    this.response = { results };
    act(() => this.onload?.());
  }
  breaksOff() {
    act(() => this.onerror?.());
  }
}

beforeEach(() => {
  Sending.all = [];
  vi.stubGlobal("XMLHttpRequest", Sending);
});
