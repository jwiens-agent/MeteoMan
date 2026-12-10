import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { uploadEpw } from "./api";
import UploadPanel from "./UploadPanel";

afterEach(() => vi.unstubAllGlobals());

describe("uploadEpw", () => {
  it("posts multipart form data to /api/uploads and returns the answer", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ upload_id: "x" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const out = await uploadEpw(new File(["abc"], "a.epw"));
    expect(out).toEqual({ upload_id: "x" });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/uploads");
    expect(init.method).toBe("POST");
    expect((init.body as FormData).get("file")).toBeInstanceOf(File);
  });

  it("throws the server's detail on 413", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "the file is larger than the 10 MB limit" }), { status: 413 })),
    );
    await expect(uploadEpw(new File(["abc"], "a.epw"))).rejects.toThrow("the file is larger than the 10 MB limit");
  });
});

describe("UploadPanel", () => {
  it("tells the owner an unused upload is deleted after 24 hours and reports the result", async () => {
    const onChange = vi.fn();
    const result = {
      upload_id: "c".repeat(32),
      years: [2018, 2019],
      site: { name: "Munich", country: "DE", lat: 48, lon: 11, elevation_m: 520, tz_offset_h: 1, wmo: "1" },
      typical: { is_typical: false, reasons: [] },
    };
    render(<UploadPanel maxBytes={1024} onChange={onChange} upload={vi.fn().mockResolvedValue(result)} />);
    expect(screen.getByText(/deleted after 24 hours/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/EPW file/), { target: { files: [new File(["x"], "a.epw")] } });
    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith(result));
    expect(screen.getByRole("status")).toHaveTextContent("Munich");
    expect(screen.getByRole("status")).toHaveTextContent("2018, 2019");
  });
});

describe("UploadPanel (controlled)", () => {
  const result = {
    upload_id: "c".repeat(32),
    years: [2001],
    site: { name: "Munich", country: "DE", lat: 48, lon: 11, elevation_m: 520, tz_offset_h: 1, wmo: "1" },
    typical: { is_typical: true, reasons: [] },
  };

  it("shows the value it is given, with the warning, and Remove calls onChange(null)", () => {
    const onChange = vi.fn();
    render(<UploadPanel maxBytes={1024} value={result} onChange={onChange} />);
    expect(screen.getByRole("status")).toHaveTextContent("Munich");
    expect(screen.getByText(/Warning: typical-year file/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove file" }));
    expect(onChange).toHaveBeenCalledWith(null);
  });

  it("shows nothing for value=null even after an upload it did not keep", () => {
    render(<UploadPanel maxBytes={1024} value={null} />);
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove file" })).toBeNull();
  });
});
