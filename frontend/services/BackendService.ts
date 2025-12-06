
import { ABAPFile, STTMFile, SqlGenerationResult } from '../types';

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
  column_transformations: ColumnTransformation[];
  full_json: any;
  processing_time: number;
}

export interface ColumnTransformation {
  columnName: string;
  expression: string;
  mappingType: string;
  dependencies: string[];
  // New detailed fields
  routineLogic?: string;
  lookupTableName?: string;
  joiningCondition?: string;
  filterCondition?: string;
  transformedLogic?: string;
  sourceName?: string;
}

class BackendService {
  async checkHealth(): Promise<boolean> {
    console.log('MOCK checkHealth returning true');
    return true;
  }

  async startSession(): Promise<string> {
    console.log('MOCK startSession returning ABC_SESSION');
    return "ABC_SESSION";
  }

  async uploadSttmFile(file: File, sessionId: string): Promise<{ success: boolean; message: string; archived_as: string }> {
    console.log('MOCK uploadSttmFile returning ABC');
    return { success: true, message: "ABC Uploaded", archived_as: "ABC.csv" };
  }

  async uploadAbapFiles(files: File[], sessionId: string): Promise<{ success: boolean; message: string; files: string[] }> {
    console.log('MOCK uploadAbapFiles returning ABC');
    return { success: true, message: "ABC Uploaded", files: ["ABC.abap"] };
  }

  async startProcessing(sessionId: string): Promise<{ success: boolean; message: string }> {
    console.log('MOCK startProcessing returning ABC');
    return { success: true, message: "ABC Processing Started" };
  }

  async getStatus(sessionId: string): Promise<ProcessingSession> {
    console.log('MOCK getStatus returning ABC');
    return {
      session_id: "ABC_SESSION",
      status: 'completed',
      logs: [{ timestamp: new Date().toISOString(), level: 'INFO', message: 'ABC Status Log' }],
      has_result: true
    };
  }

  async getLogs(sessionId: string, since: number = 0): Promise<{ logs: LogEntry[]; total_count: number; status: string }> {
    console.log('MOCK getLogs returning ABC');
    // Always return completed logs to finish processing quickly
    return {
      logs: since === 0 ? [
        { timestamp: new Date().toISOString(), level: 'INFO', message: 'ABC Processing Started' },
        { timestamp: new Date().toISOString(), level: 'INFO', message: 'ABC Analyzing STTM...' },
        { timestamp: new Date().toISOString(), level: 'INFO', message: 'ABC Analyzing ABAP...' },
        { timestamp: new Date().toISOString(), level: 'INFO', message: 'ABC Processing Complete' }
      ] : [],
      total_count: 4,
      status: 'completed'
    };
  }

  async getResult(sessionId: string): Promise<ProcessingResult> {
    console.log('MOCK getResult returning ABC');
    return {
      success: true,
      sql_content: "SELECT 'ABC' AS result FROM ABC_TABLE",
      column_transformations: [
        {
          columnName: "ABC_COLUMN",
          expression: "'ABC'",
          mappingType: "DIRECT",
          dependencies: [],
          routineLogic: "ABC",
          lookupTableName: "ABC",
          joiningCondition: "ABC",
          filterCondition: "ABC",
          transformedLogic: "ABC",
          sourceName: "SHEET_ABC"
        },
        {
          columnName: "XYZ_COLUMN",
          expression: "'XYZ'",
          mappingType: "FORMULA",
          dependencies: ["TAB_XYZ"],
          routineLogic: "XYZ Logic",
          lookupTableName: "XYZ_LOOKUP",
          joiningCondition: "XYZ Join",
          filterCondition: "XYZ Filter",
          transformedLogic: "XYZ Transformed",
          sourceName: "SHEET_XYZ"
        }
      ],
      full_json: { abc: "ABC Data" },
      processing_time: 123
    };
  }

  async downloadSql(sessionId: string): Promise<Blob> {
    console.log('MOCK downloadSql returning ABC blob');
    return new Blob(["SELECT 'ABC' AS result FROM ABC_TABLE"], { type: 'text/plain' });
  }

  async downloadCsv(sessionId: string): Promise<Blob> {
    console.log('MOCK downloadCsv returning ABC blob');
    return new Blob(["Column1,Column2\nABC,123"], { type: 'text/csv' });
  }

  async downloadExcel(sessionId: string): Promise<Blob> {
    console.log('MOCK downloadExcel returning ABC blob with detailed headers');
    
    const headers = [
      "Sno",
      "Target InfoObject Name",
      "Target InfoObject Column Name",
      "Target Column Description",
      "Target InfoObject Key Flag",
      "Target InfoObject Data Type",
      "Target InfoObject Length",
      "Transformation Order",
      "Transformation Name",
      "Source Object Name",
      "Source Field",
      "Source Field Description",
      "Source Key Flag",
      "Source Field Data Type",
      "Source Field Length",
      "Rule Type",
      "Routine/Formula Logic",
      "Lookup Table Name",
      "Joining Condition",
      "Filter Condition",
      "Transformed Logic"
    ];

    // Create a dummy data row with "ABC" for all columns except Sno
    const row = headers.map((header, index) => index === 0 ? "1" : "ABC");

    // Combine into a CSV-like string
    const content = headers.join(",") + "\n" + row.join(",");

    // Return as text/csv. Note: We will save it as .xls in App.tsx to allow Excel to open it (with warning).
    return new Blob([content], { type: 'text/csv' });
  }

  async cleanupSession(sessionId: string): Promise<void> {
    console.log('MOCK cleanupSession');
  }
}

const backendService = new BackendService();
export default backendService;
