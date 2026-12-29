import { useRef, useState, type ChangeEvent, type DragEvent } from 'react';
import { ApiError, uploadDataset } from '../services/api';
import type { DatasetSummary } from '../types/dataset';

interface DatasetUploadProps {
  onUploaded: (dataset: DatasetSummary) => void;
}

function worksheetSheets(payload: unknown): string[] | null {
  if (typeof payload !== 'object' || payload === null || !('sheets' in payload)) {
    return null;
  }
  const sheets = (payload as { sheets?: unknown }).sheets;
  return Array.isArray(sheets) ? sheets.filter((sheet): sheet is string => typeof sheet === 'string') : null;
}

export default function DatasetUpload({ onUploaded }: DatasetUploadProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [sheets, setSheets] = useState<string[]>([]);
  const [selectedSheet, setSelectedSheet] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const isXlsx = file?.name.toLowerCase().endsWith('.xlsx') ?? false;

  function chooseFile(nextFile: File | null) {
    setFile(nextFile);
    setSheets([]);
    setSelectedSheet('');
    setError(null);
    if (!nextFile && inputRef.current) {
      inputRef.current.value = '';
    }
  }

  function handleInputChange(event: ChangeEvent<HTMLInputElement>) {
    chooseFile(event.target.files?.[0] ?? null);
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(true);
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
    chooseFile(event.dataTransfer.files?.[0] ?? null);
  }

  async function handleSubmit() {
    if (!file || uploading) return;
    if (isXlsx && sheets.length > 0 && !selectedSheet) {
      setError('Select a worksheet before importing this workbook.');
      return;
    }

    setUploading(true);
    setError(null);
    try {
      const dataset = await uploadDataset(file, isXlsx ? selectedSheet || undefined : undefined);
      chooseFile(null);
      onUploaded(dataset);
    } catch (reason) {
      if (reason instanceof ApiError) {
        const requiredSheets = worksheetSheets(reason.payload);
        if (reason.status === 422 && requiredSheets && requiredSheets.length > 0) {
          setSheets(requiredSheets);
          setSelectedSheet(requiredSheets[0]);
          setError(null);
        } else {
          setError(reason.message);
        }
      } else {
        setError(reason instanceof Error ? reason.message : 'Upload failed.');
      }
    } finally {
      setUploading(false);
    }
  }

  return (
    <section className="panel upload-panel" aria-labelledby="upload-title">
      <div className="panel-heading">
        <div>
          <div className="eyebrow">Import</div>
          <h2 id="upload-title">Add a local dataset</h2>
        </div>
        <span className="format-note">CSV or XLSX</span>
      </div>

      <div
        className={`dropzone ${dragActive ? 'dropzone-active' : ''}`}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".csv,.xlsx"
          className="visually-hidden"
          onChange={handleInputChange}
          aria-label="Choose dataset file"
        />
        <div className="dropzone-copy">
          <strong>{file ? file.name : 'Drop a CSV or XLSX file here'}</strong>
          <span>{file ? `${formatFileSize(file.size)} selected` : 'or choose a file from your computer'}</span>
        </div>
        <button type="button" className="button-secondary" onClick={() => inputRef.current?.click()}>
          Browse
        </button>
      </div>

      {sheets.length > 0 ? (
        <label className="field">
          <span>Worksheet</span>
          <select value={selectedSheet} onChange={(event) => setSelectedSheet(event.target.value)}>
            {sheets.map((sheet) => (
              <option key={sheet} value={sheet}>
                {sheet}
              </option>
            ))}
          </select>
        </label>
      ) : null}

      {error ? <div className="inline-error" role="alert">{error}</div> : null}

      <div className="upload-actions">
        <button type="button" className="button-primary" onClick={handleSubmit} disabled={!file || uploading}>
          {uploading ? 'Importing…' : sheets.length > 0 ? 'Import worksheet' : 'Import dataset'}
        </button>
        {file ? (
          <button type="button" className="button-ghost" onClick={() => chooseFile(null)} disabled={uploading}>
            Clear
          </button>
        ) : null}
      </div>
      <p className="helper-text">Files are parsed locally. Uploaded contents are never sent to an external service.</p>
    </section>
  );
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
