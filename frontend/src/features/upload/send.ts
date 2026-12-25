import { offline, problemFrom } from "@/lib/api/client";
import type { UploadResult } from "@/lib/api/types";
import type { Send } from "./queue";

/** Uploads files in one request. Not with fetch, which can't say how far it has come. */
export const sendFiles: Send = (files, { force, onProgress }) =>
  new Promise((resolve, reject) => {
    const form = new FormData();
    for (const file of files) form.append("files", file, file.name);
    const request = new XMLHttpRequest();
    request.open("POST", `/api/v1/documents?force=${force}`);
    request.responseType = "json";
    request.upload.onprogress = (event) => onProgress(event.loaded);
    request.onerror = () => reject(offline());
    request.onload = () => {
      if (request.status < 300 && request.response) {
        resolve((request.response as { results: UploadResult[] }).results);
      } else {
        reject(problemFrom(request.status, request.response));
      }
    };
    request.send(form);
  });
