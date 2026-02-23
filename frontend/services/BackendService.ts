import { ABAPFile, STTMFile, SqlGenerationResult } from '../types';

// const BACKEND_URL = 'http://127.0.0.1:5715';
const BACKEND_URL = "https://sttm-to-sql-backendapp-b0e3gtgwg5h4euad.eastus2-01.azurewebsites.net";



/* ===================== TYPES ===================== */

export interface ProcessingSession {
  session_id: string;
  status: 'initialized' | 'processing' | 'completed' | 'failed';
  logs: LogEntry[];
  error?: string;
  has_result: boolean;
}

export interface LogEntry {
  timestamp: string;
  level: 'INFO' | 'WARNING' | 'ERROR';
  message: string;
}

export interface ProcessingResult {
  success: boolean;
  sql_content: string;
  sql_outputs?: Record<string, string>; // ✅ add this
  column_transformations: ColumnTransformation[];
  full_json: any;
  processing_time: number;
}

export interface ColumnTransformation {
  columnName: string;
  expression: string;
  mappingType: string;
  dependencies: string[];

  routineLogic?: string;
  lookupTableName?: string;
  joiningCondition?: string;
  filterCondition?: string;
  transformedLogic?: string;
  sourceName?: string;
}

/* ===================== BACKEND SERVICE ===================== */

class BackendService {
  private currentSessionId: string | null = null;

  /* ---------- Health ---------- */

  async checkHealth(): Promise<boolean> {
    try {
      const res = await fetch(`${BACKEND_URL}/health`);
      return res.ok;
    } catch {
      return false;
    }
  }

  /* ---------- Session ---------- */

  async startSession(): Promise<string> {
    const res = await fetch(`${BACKEND_URL}/start-session`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' }
    });

    if (!res.ok) throw new Error('Failed to start session');

    const data = await res.json();
    this.currentSessionId = data.session_id;
    return data.session_id;
  }

  /* ---------- Upload STTM ---------- */

  async uploadSttmFile(
    file: File,
    sessionId: string
  ): Promise<{ success: boolean; message: string; archived_as: string }> {

    const formData = new FormData();
    formData.append('file', file);
    formData.append('session_id', sessionId);

    const res = await fetch(`${BACKEND_URL}/upload-sttm`, {
      method: 'POST',
      body: formData
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || 'STTM upload failed');
    }

    return res.json();
  }

  /* ---------- Upload ABAP ---------- */

  async uploadAbapFiles(
    files: File[],
    sessionId: string
  ): Promise<{ success: boolean; message: string; files: string[] }> {

    const formData = new FormData();
    files.forEach(file => formData.append('files', file));
    formData.append('session_id', sessionId);

    const res = await fetch(`${BACKEND_URL}/upload-abap`, {
      method: 'POST',
      body: formData
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || 'ABAP upload failed');
    }

    return res.json();
  }

  /* ---------- Processing ---------- */

  async startProcessing(sessionId: string): Promise<{ success: boolean; message: string }> {
    const res = await fetch(`${BACKEND_URL}/process`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId })
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || 'Failed to start processing');
    }

    return res.json();
  }

  async getStatus(sessionId: string): Promise<ProcessingSession> {
    const res = await fetch(`${BACKEND_URL}/status/${sessionId}`);

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || 'Failed to fetch status');
    }

    return res.json();
  }

  async getLogs(sessionId: string, since = 0): Promise<{ logs: LogEntry[]; total_count: number; status: string }> {
    const res = await fetch(`${BACKEND_URL}/logs/${sessionId}?since=${since}`);

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || 'Failed to fetch logs');
    }

    return res.json();
  }

  async setExecutionOrder(
  sessionId: string,
  executionOrder: string[]
): Promise<{ success: boolean }> {

  const res = await fetch(`${BACKEND_URL}/set-execution-order`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      session_id: sessionId,
      execution_order: executionOrder
    })
  });

  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.error || "Failed to set execution order");
  }

  return res.json();
}

  /* ---------- Result ---------- */

  async getResult(sessionId: string): Promise<ProcessingResult> {
    const res = await fetch(`${BACKEND_URL}/result/${sessionId}`);

    if (!res.ok) {
      const text = await res.text();
      throw new Error(text);
    }

    const rawText = await res.text();

    const safeText = rawText
      .replace(/\bNaN\b/g, 'null')
      .replace(/\bInfinity\b/g, 'null')
      .replace(/\b-Infinity\b/g, 'null');

    return JSON.parse(safeText);
  }

  async updateTransformations(
    sessionId: string, 
    sheetName: string, 
    transformations: ColumnTransformation[]
  ): Promise<{ success: boolean; consolidated_sql: string }> {
    const res = await fetch(`${BACKEND_URL}/update-transformations`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sessionId,
        sheet_name: sheetName,
        transformations: transformations
      })
    });

    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || 'Failed to update transformations');
    }

    return res.json();
  }
  /* ---------- Downloads ---------- */

  async downloadSql(sessionId: string): Promise<Blob> {
    try {
      const response = await fetch(`${BACKEND_URL}/download-sql/${sessionId}`);

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.error || `HTTP error! status: ${response.status}`);
      }

      return await response.blob();
    } catch (error) {
      console.error('Error downloading SQL:', error);
      throw error;
    }
  }

  async downloadCsv(sessionId: string): Promise<Blob> {
    const res = await fetch(`${BACKEND_URL}/download-csv/${sessionId}`);
    if (!res.ok) throw new Error('CSV download failed');
    return res.blob();
  }

async downloadExcel(sessionId: string, sheetName: string): Promise<Blob> {
    console.log("⬇️ [downloadExcel] sessionId:", sessionId);
    console.log("⬇️ [downloadExcel] sheetName:", sheetName);

    const url = `${BACKEND_URL}/download_excel/${sessionId}/${encodeURIComponent(sheetName)}`;
    console.log("⬇️ [downloadExcel] URL:", url);

    const response = await fetch(url);

    console.log("⬇️ [downloadExcel] response status:", response.status);

    if (!response.ok) {
        throw new Error("Failed to download Excel file");
    }

    const blob = await response.blob();
    console.log("⬇️ [downloadExcel] blob type:", blob.type, "size:", blob.size);

    return blob;
}

async downloadExcelWorkbook(sessionId: string): Promise<Blob> {
    console.log("⬇️ [downloadExcelWorkbook] sessionId:", sessionId);

    const url = `${BACKEND_URL}/download_excel_workbook/${sessionId}`;
    console.log("⬇️ [downloadExcelWorkbook] URL:", url);

    const response = await fetch(url);

    if (!response.ok) {
        throw new Error("Failed to download Excel workbook");
    }

    return await response.blob();
}



  /* ---------- Cleanup ---------- */

  async cleanupSession(sessionId: string): Promise<void> {
    await fetch(`${BACKEND_URL}/cleanup/${sessionId}`, { method: 'POST' });
  }
}

/* ===================== EXPORT ===================== */

const backendService = new BackendService();
export default backendService;

/* ===================== GENERATE SQL FLOW ===================== */

export const generateSql = async (
  sttmFile: STTMFile,
  abapFiles: ABAPFile[]
): Promise<SqlGenerationResult & { sessionId: string }> => {

  const sessionId = await backendService.startSession();

  const ext = sttmFile.name.split('.').pop()?.toLowerCase();
  const mimeType = ext === 'xlsx' || ext === 'xls'
    ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    : 'text/csv';

  const sttmBlob = new Blob([sttmFile.content], { type: mimeType });
  const sttmFileObj = new File([sttmBlob], sttmFile.name, { type: mimeType });

  await backendService.uploadSttmFile(sttmFileObj, sessionId);

  if (abapFiles.length > 0) {
    const abapFileObjs = abapFiles.map(f => new File([
      new Blob([f.content], { type: 'text/plain' })
    ], f.name));

    await backendService.uploadAbapFiles(abapFileObjs, sessionId);
  }

  await backendService.startProcessing(sessionId);

  let attempts = 0;
  const maxAttempts = 60;

  while (attempts < maxAttempts) {
    const status = await backendService.getStatus(sessionId);

    if (status.status === 'completed') {
      const result = await backendService.getResult(sessionId);
     // await backendService.cleanupSession(sessionId);

      return {
        sessionId: sessionId,
        finalSql: result.sql_content,
        columnExpressions: result.column_transformations.map(ct => ({
          columnName: ct.columnName,
          expression: ct.expression
        }))
      };
    }

    if (status.status === 'failed') {
      await backendService.cleanupSession(sessionId);
      throw new Error(status.error || 'Processing failed');
    }

    await new Promise(r => setTimeout(r, 5000));
    attempts++;
  }

  await backendService.cleanupSession(sessionId);
  throw new Error('Processing timed out');
};
