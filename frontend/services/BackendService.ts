
import { json } from 'stream/consumers';
import { ABAPFile, STTMFile, SqlGenerationResult } from '../types';


const BACKEND_URL = 'http://127.0.0.1:5715';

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
  private currentSessionId: string | null = null;

  /**
   * Start a new processing session
   */
  async startSession(): Promise<string> {
    console.log('🌐 BackendService.startSession() called');
    console.log('🌐 Making request to:', `${BACKEND_URL}/start-session`);

    try {
      const response = await fetch(`${BACKEND_URL}/start-session`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
      });

      console.log('🌐 Response received:', response.status, response.statusText);

      if (!response.ok) {
        console.log('❌ Response not OK:', response.status);
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      const data = await response.json();
      console.log('🌐 Response data:', data);
      this.currentSessionId = data.session_id;
      console.log('✅ Session ID set:', data.session_id);
      return data.session_id;
    } catch (error) {
      console.error('❌ Error starting session:', error);
      console.error('❌ Error details:', error.message, error.stack);
      if (error.name === 'AbortError') {
        throw new Error('Request timed out. Please try again or check your connection.');
      }
      throw new Error('Failed to start processing session. Please check if the backend server is running.');
    }
  }

  /**
   * Upload STTM CSV file
   */
  async uploadSttmFile(file: File, sessionId: string): Promise<{ success: boolean; message: string; archived_as: string }> {
    console.log('🔄 uploadSttmFile called with:', { fileName: file.name, fileSize: file.size, sessionId });
    try {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('session_id', sessionId);

      console.log('📤 Making upload request to:', `${BACKEND_URL}/upload-sttm`);
      const response = await fetch(`${BACKEND_URL}/upload-sttm`, {
        method: 'POST',
        body: formData,
      });

      console.log('📥 Upload response received:', { status: response.status, ok: response.ok });

      if (!response.ok) {
        const errorData = await response.json();
        console.error('❌ Upload failed with error:', errorData);
        throw new Error(errorData.error || `HTTP error! status: ${response.status}`);
      }

      const result = await response.json();
      console.log('✅ Upload successful:', result);
      return result;
    } catch (error) {
      console.error('❌ Error uploading STTM file:', error);
      throw error;
    }
  }

  /**
   * Upload ABAP files
   */
  async uploadAbapFiles(files: File[], sessionId: string): Promise<{ success: boolean; message: string; files: string[] }> {
    try {
      const formData = new FormData();
      files.forEach(file => {
        formData.append('files', file);
      });
      formData.append('session_id', sessionId);

      const response = await fetch(`${BACKEND_URL}/upload-abap`, {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.error || `HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Error uploading ABAP files:', error);
      throw error;
    }
  }

  /**
   * Start processing the uploaded files
   */
  async startProcessing(sessionId: string): Promise<{ success: boolean; message: string }> {
    try {
      const response = await fetch(`${BACKEND_URL}/process`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ session_id: sessionId }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.error || `HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Error starting processing:', error);
      throw error;
    }
  }

  /**
   * Get current processing status and logs
   */
  async getStatus(sessionId: string): Promise<ProcessingSession> {
    try {
      const response = await fetch(`${BACKEND_URL}/status/${sessionId}`);

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.error || `HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Error getting status:', error);
      throw error;
    }
  }

  /**
   * Get real-time logs since a specific point
   */
  async getLogs(sessionId: string, since: number = 0): Promise<{ logs: LogEntry[]; total_count: number; status: string }> {
    try {
      const response = await fetch(`${BACKEND_URL}/logs/${sessionId}?since=${since}`);

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.error || `HTTP error! status: ${response.status}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Error getting logs:', error);
      throw error;
    }
  }

  /**
   * Get the final processing result
   */
 async getResult(sessionId: string): Promise<ProcessingResult> {
  try {
    const response = await fetch(`${BACKEND_URL}/result/${sessionId}`);

    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(`Backend error: ${errorText}`);
    }

    // Read raw text (NOT response.json)
    const rawText = await response.text();
    console.log("📄 Raw backend text:", rawText);

    // Sanitize invalid JSON values: NaN, Infinity, -Infinity
    const safeText = rawText
      .replace(/\bNaN\b/g, "null")
      .replace(/\bInfinity\b/g, "null")
      .replace(/\b-Infinity\b/g, "null");

    let jsonParsed;
    try {
      jsonParsed = JSON.parse(safeText);
    } catch (parseError) {
      console.error("❌ JSON parse failed. Sanitized text:", safeText);
      throw new Error("Invalid JSON returned by backend.");
    }

    console.log("🔍 Parsed JSON:", jsonParsed);
    return jsonParsed;

  } catch (error) {
    console.error("Error getting result:", error);
    throw error;
  }
}


  /**
   * Download the generated SQL file
   */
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
    console.log('MOCK downloadCsv returning ABC blob');
    return new Blob(["Column1,Column2\nABC,123"], { type: 'text/csv' });
  }
async downloadExcel(sessionId: string): Promise<Blob> {
    const response = await fetch(`http://127.0.0.1:5715/download_excel/${sessionId}`);

    if (!response.ok) {
        throw new Error("Failed to download Excel file");
    }

    return await response.blob();
}



  // async downloadExcel(sessionId: string): Promise<Blob> {
  //   console.log('MOCK downloadExcel returning ABC blob with detailed headers');
    
  //   const headers = [
  //     "Sno",
  //     "Target InfoObject Name",
  //     "Target InfoObject Column Name",
  //     "Target Column Description",
  //     "Target InfoObject Key Flag",
  //     "Target InfoObject Data Type",
  //     "Target InfoObject Length",
  //     "Transformation Order",
  //     "Transformation Name",
  //     "Source Object Name",
  //     "Source Field",
  //     "Source Field Description",
  //     "Source Key Flag",
  //     "Source Field Data Type",
  //     "Source Field Length",
  //     "Rule Type",
  //     "Routine/Formula Logic",
  //     "Lookup Table Name",
  //     "Joining Condition",
  //     "Filter Condition",
  //     "Transformed Logic"
  //   ];

  //   // Create a dummy data row with "ABC" for all columns except Sno
  //   const row = headers.map((header, index) => index === 0 ? "1" : "ABC");

  //   // Combine into a CSV-like string
  //   const content = headers.join(",") + "\n" + row.join(",");

  //   // Return as text/csv. Note: We will save it as .xls in App.tsx to allow Excel to open it (with warning).
  //   return new Blob([content], { type: 'text/csv' });
  // }
  /**
   * Clean up the processing session
   */
  async cleanupSession(sessionId: string): Promise<void> {
    try {
      const response = await fetch(`${BACKEND_URL}/cleanup/${sessionId}`, {
        method: 'POST',
      });

      if (!response.ok) {
        console.warn(`Failed to cleanup session ${sessionId}`);
      }
    } catch (error) {
      console.warn('Error during cleanup:', error);
    }
  }

  /**
   * Check if backend server is healthy
   */
  async checkHealth(): Promise<boolean> {
    console.log('🔍 BackendService.checkHealth() called');
    console.log('🔍 Checking backend health at:', `${BACKEND_URL}/health`);
    try {
      const response = await fetch(`${BACKEND_URL}/health`, {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json',
        },
        mode: 'cors',
      });
      console.log('🔍 Health check response received');
      console.log('🔍 Response status:', response.status);
      console.log('🔍 Response ok:', response.ok);
      console.log('🔍 Response headers:', Object.fromEntries(response.headers.entries()));

      if (response.ok) {
        const data = await response.json();
        console.log('🔍 Response data:', data);
        return true;
      } else {
        console.log('❌ Response not OK:', response.status, response.statusText);
        return false;
      }
    } catch (error) {
      console.error('❌ Backend health check failed with error:', error);
      console.error('❌ Error type:', error.constructor.name);
      console.error('❌ Error message:', error.message);
      console.error('❌ Error stack:', error.stack);
      console.error('❌ Full error object:', JSON.stringify(error, Object.getOwnPropertyNames(error)));
      return false;
    }
  }

  // Test method for debugging
  async testConnection(): Promise<void> {
    console.log('🧪 Testing connection to backend...');
    const healthy = await this.checkHealth();
    console.log('🧪 Connection test result:', healthy ? 'SUCCESS' : 'FAILED');
  }
}
export const generateSql = async (sttmFile: STTMFile, abapFiles: ABAPFile[]): Promise<SqlGenerationResult> => {
  try {
    // Start session
       const sessionId = await backendService.startSession();
    const fileExt = sttmFile.name.split(".").pop().toLowerCase();

        let mimeType;
        if (fileExt === "xlsx" || fileExt === "xls") {
          mimeType = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
        } else {
          mimeType = "text/csv"; // default fallback
    }
    // Create File objects from the STTMFile and ABAPFile interfaces
    const sttmBlob = new Blob([sttmFile.content], { type: mimeType });
    const sttmFileObj = new File([sttmBlob], sttmFile.name, { type: mimeType });


    // Upload STTM file
    await backendService.uploadSttmFile(sttmFileObj, sessionId);

    // Upload ABAP files if any
    if (abapFiles.length > 0) {
      const abapFileObjs = abapFiles.map(abapFile => {
        const blob = new Blob([abapFile.content], { type: 'text/plain' });
        return new File([blob], abapFile.name, { type: 'text/plain' });
      });
      await backendService.uploadAbapFiles(abapFileObjs, sessionId);
    }

    // Start processing
    await backendService.startProcessing(sessionId);

    // Poll for completion
    let attempts = 0;
    const maxAttempts = 60; // 5 minutes with 5-second intervals

    while (attempts < maxAttempts) {
      const status = await backendService.getStatus(sessionId);

      if (status.status === 'completed') {
        const result = await backendService.getResult(sessionId);

        // Convert to legacy format
        const columnExpressions = result.column_transformations.map(ct => ({
          columnName: ct.columnName,
          expression: ct.expression
        }));

        // Cleanup session
        await backendService.cleanupSession(sessionId);

        return {
          finalSql: result.sql_content,
          columnExpressions: columnExpressions
        };
      } else if (status.status === 'failed') {
        await backendService.cleanupSession(sessionId);
        throw new Error(status.error || 'Processing failed');
      }

      // Wait 5 seconds before next poll
      await new Promise(resolve => setTimeout(resolve, 5000));
      attempts++;
    }

    // Timeout
    await backendService.cleanupSession(sessionId);
    throw new Error('Processing timed out');

  } catch (error) {
    console.error('Error in generateSql:', error);
    throw error;
  }
};

const backendService = new BackendService();
export default backendService;
