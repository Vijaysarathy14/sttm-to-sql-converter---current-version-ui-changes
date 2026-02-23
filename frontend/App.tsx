
import React, { useState, useCallback, useEffect, useRef } from 'react';
import { AppStep } from './types';
import { Stepper } from './components/Stepper';
import { FileUpload } from './components/FileUpload';
import { CodeBlock } from './components/CodeBlock';
import LogDisplay from './components/LogDisplay';
import ColumnTransformations from './components/ColumnTransformations';
import "reactflow/dist/style.css";

import backendService, { ProcessingSession, LogEntry, ColumnTransformation } from './services/BackendService';
import {
  DndContext,
  closestCenter,
  PointerSensor,
  useSensor,
  useSensors
} from "@dnd-kit/core";

import {
  SortableContext,
  verticalListSortingStrategy,
  useSortable,
  arrayMove
} from "@dnd-kit/sortable";

import { CSS } from "@dnd-kit/utilities";
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  Node,
  Edge,
} from "reactflow";

import "reactflow/dist/style.css";

import { CodeBracketIcon, DownloadIcon, PencilIcon, ChevronDownIcon } from './components/icons';

function SortableItem({
  id,
  onRemove,
}: {
  id: string;
  onRemove: (id: string) => void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition } =
    useSortable({ id });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };

  return (
    <div
      ref={setNodeRef}
      style={style}
      className="bg-slate-100 p-3 rounded mb-2 flex justify-between items-center"
    >
      {/* Drag Handle Area */}
      <div
        {...attributes}
        {...listeners}
        className="cursor-grab flex-1"
      >
        {id}
      </div>

      {/* Remove Button */}
      <button
        onClick={() => onRemove(id)}
        className="ml-4 text-red-600 font-bold hover:text-red-800"
      >
        ✕
      </button>
    </div>
  );
}


export const App: React.FC = () => {
    // Main application state
    const [isConsolidating, setIsConsolidating] = useState(false);
    const [currentStep, setCurrentStep] = useState<AppStep>(AppStep.UPLOAD_STTM);
    const [sessionId, setSessionId] = useState<string | null>(null);
    const [isLoading, setIsLoading] = useState<boolean>(false);
    const [error, setError] = useState<string | null>(null);
    const [backendHealthy, setBackendHealthy] = useState<boolean>(true);

    // File upload state
    const [sttmFile, setSttmFile] = useState<File | null>(null);
   // const [abapFiles, setAbapFiles] = useState<File[]>([]);
    const [uploadedSttmName, setUploadedSttmName] = useState<string>('');
   // const [uploadedAbapNames, setUploadedAbapNames] = useState<string[]>([]);

    // Processing state
    const [logs, setLogs] = useState<LogEntry[]>([]);
    const [isProcessing, setIsProcessing] = useState<boolean>(false);
    const [processingStatus, setProcessingStatus] = useState<string>('initialized');

    // Results state
    const [generatedSql, setGeneratedSql] = useState<string>('');
    const [columnTransformations, setColumnTransformations] = useState<ColumnTransformation[]>([]);
    const [fullJsonResult, setFullJsonResult] = useState<any>(null);
    
    // UI Filter State - Initialize as empty, will be set when data is loaded
    const [selectedSource, setSelectedSource] = useState<string>('');
    // Download Menu State
    const [isDownloadMenuOpen, setIsDownloadMenuOpen] = useState(false);
    const downloadMenuRef = useRef<HTMLDivElement>(null);
    const [sqlOutputs, setSqlOutputs] = useState<Record<string, string>>({});
const [showFlowModal, setShowFlowModal] = useState(false);
const [selectedSheets, setSelectedSheets] = useState<string[]>([]);
const [isExecutionConfirmed, setIsExecutionConfirmed] = useState(false);

const sensors = useSensors(
  useSensor(PointerSensor)
);
    // Close menu when clicking outside
    useEffect(() => {
        function handleClickOutside(event: MouseEvent) {
            if (downloadMenuRef.current && !downloadMenuRef.current.contains(event.target as globalThis.Node)) {
                setIsDownloadMenuOpen(false);
            }
        }
        document.addEventListener("mousedown", handleClickOutside);
        return () => {
            document.removeEventListener("mousedown", handleClickOutside);
        };
    }, []);

    // Poll for logs during processing
    useEffect(() => {
        let pollInterval: any;
        let pollCount = 0;
        const maxPolls = 300; // 10 minutes with 2-second intervals

        if (isProcessing && sessionId) {
            pollInterval = setInterval(async () => {
                pollCount++;

                // Timeout after 10 minutes
                if (pollCount >= maxPolls) {
                    setIsProcessing(false);
                    setProcessingStatus('timeout');
                    setError('Processing timed out after 10 minutes. Please try again or check your files.');
                    return;
                }

                try {
                    const logData = await backendService.getLogs(sessionId, logs.length);
                    if (logData.logs.length > 0) {
                        setLogs(prevLogs => [...prevLogs, ...logData.logs]);
                    }

                    // Check if processing is complete
                    if (logData.status === 'completed') {
                        setIsProcessing(false);
                        setProcessingStatus('completed');
                        await handleProcessingComplete();
                    } else if (logData.status === 'failed') {
                        setIsProcessing(false);
                        setProcessingStatus('failed');
                        setError('Processing failed. Check the logs for details.');
//                         setCurrentStep(AppStep.UPLOAD_ABAP); // Allow user to retry
                    }
                } catch (error) {
                    console.error('Error polling logs:', error);
                    // Stop polling on persistent errors
                    setIsProcessing(false);
                    setProcessingStatus('error');
                    setError('Failed to communicate with backend server.');
                }
            }, 2000); // Poll every 2 seconds
        }

        return () => {
            if (pollInterval) {
                clearInterval(pollInterval);
            }
        };
    }, [isProcessing, sessionId, logs.length]);

    // Check backend health on component mount and force reset loading state
    useEffect(() => {
        // Force reset all states on component mount
        setIsLoading(false);
        setError(null);
        setIsProcessing(false);

        const checkBackendHealth = async () => {
            console.log('🔄 App.tsx: Starting backend health check...');
            const healthy = await backendService.checkHealth();
            console.log('🔄 App.tsx: Health check result:', healthy);
            setBackendHealthy(healthy);
            if (!healthy) {
                console.log('❌ App.tsx: Setting backend as unhealthy');
                setError(`Backend server is not responding. Please make sure the backend server is running and accessible.`);
            } else {
                console.log('✅ App.tsx: Backend is healthy, clearing error');
                setError(null);
            }
        };

        checkBackendHealth();
    }, []);

    // Reset loading state when returning to UPLOAD_STTM step
    useEffect(() => {
        if (currentStep === AppStep.UPLOAD_STTM) {
            setIsLoading(false);
        }
    }, [currentStep]);
useEffect(() => {
    if (!selectedSource || !sqlOutputs) return;

    console.log('🧠 Selected sheet:', selectedSource);
    console.log('🧠 Available SQL keys:', Object.keys(sqlOutputs));

    const sqlKey =
        Object.keys(sqlOutputs).find(key => key === selectedSource) ||
        Object.keys(sqlOutputs)[0];

    console.log('🧠 Resolved SQL key:', sqlKey);

    setGeneratedSql(sqlOutputs[sqlKey] || '');
}, [selectedSource, sqlOutputs]);


    const handleProcessingComplete = async () => {
        if (!sessionId) return;

        try {
            const result = await backendService.getResult(sessionId);
            console.log('Processing complete, received result:', result);

            setFullJsonResult(result.full_json);
            setSqlOutputs(result.sql_outputs || {});
            const sheetNames = Object.keys(result.sql_outputs || {});
            setSelectedSheets(
  sheetNames.map((sheet: string) =>
    sheet.replace(/\.csv$/i, "")
  )
);
            console.log('✅ SQL Outputs keys:', Object.keys(result.sql_outputs || {}));
            // Normalize column transformations per sheet
            const sheetTransforms: Record<string, ColumnTransformation[]> = {};
            if (result.column_transformations) {
                // Case 1: already an array
                if (Array.isArray(result.column_transformations)) {
                    sheetTransforms['Main Sheet'] = result.column_transformations.map(t => ({
                        ...t,
                        sourceName: t.sourceName || 'Main Sheet'
                    }));
                }
                // Case 2: object keyed by sheet
                else if (typeof result.column_transformations === 'object') {
                    for (const [sheet, transforms] of Object.entries(result.column_transformations)) {
                        if (Array.isArray(transforms)) {
                            sheetTransforms[sheet] = transforms.map(t => ({
                                ...t,
                                sourceName: sheet
                            }));
                        }
                    }
                }
            }

            // Flatten all transformations for easier rendering
            const normalizedTransforms = Object.values(sheetTransforms).flat();
            setColumnTransformations(normalizedTransforms);

            // Set initial selected sheet
// Set initial selected sheet
    const sheets = Object.keys(sheetTransforms);
    if (sheets.length > 0) {
        const initialSheet = sheets[0];
        setSelectedSource(initialSheet);
        // Use sql_outputs (from you logs)
        const sqlOutputs = result.sql_outputs || {};

        // Try to find the matching SQL key
        const sqlKey = Object.keys(sqlOutputs).find(key =>
            key.includes(initialSheet.replace(/\s+/g, ''))
        ) || Object.keys(sqlOutputs)[0] || ''; // fallback to first key or ''

        const sheetSql = sqlOutputs[sqlKey] || '';
        setGeneratedSql(sheetSql);
    }

            // Move to SQL view
            setCurrentStep(AppStep.VIEW_SQL);
        } catch (error) {
            console.error('Error getting results:', error);
            setError('Failed to get processing results');
        }
    };


    const handleTransformationUpdate = (index: number, field: keyof ColumnTransformation, value: any) => {
        const newTransformations = [...columnTransformations];
        
        // Handle direct value update (dependencies array is already handled in component)
        newTransformations[index] = {
            ...newTransformations[index],
            [field]: value
        };
        
        setColumnTransformations(newTransformations);
        // Note: SQL regeneration is now handled by the useEffect hook
    };

    const handleSttmUpload = useCallback((files: File[]) => {
        // Ensure loading state is reset when file is uploaded
        setIsLoading(false);
        setError(null);

        if (files[0]) {
            setSttmFile(files[0]);
            setUploadedSttmName(files[0].name);
        } else {
            setSttmFile(null);
            setUploadedSttmName('');
        }
    }, []);

//     const handleAbapUpload = useCallback((files: File[]) => {
//         setAbapFiles(files);
//         setUploadedAbapNames(files.map(f => f.name));
//     }, []);
   
    const handleStartSession = async () => {
        console.log('🚀 handleStartSession called');

        if (!backendHealthy) {
            console.log('❌ Backend not healthy, aborting');
            setError('Backend server is not available. Please start the backend server and try again.');
            return;
        }

        if (!sttmFile) {
            console.log('❌ No STTM file, aborting');
            setError('Please upload an STTM file first.');
            return;
        }

        console.log('✅ Pre-checks passed, starting session...');
        setIsLoading(true);
        setError(null);

        // Add timeout to prevent infinite loading
        const timeoutId = setTimeout(() => {
            console.log('⏰ Timeout triggered after 2 minutes');
            setIsLoading(false);
            setError('Request timed out. Please try again or check your connection.');
        }, 120000); // 2 minute timeout for file uploads

        try {
            // Start session
            console.log('📞 Calling backendService.startSession()...');
            const newSessionId = await backendService.startSession();
            console.log('✅ Session started successfully:', newSessionId);
            setSessionId(newSessionId);

            // Upload STTM file
            console.log('📁 Uploading STTM file...');
            console.log('📁 STTM file details:', { name: sttmFile.name, size: sttmFile.size, type: sttmFile.type });
            const uploadResult = await backendService.uploadSttmFile(sttmFile, newSessionId);
            console.log('✅ STTM file uploaded successfully:', uploadResult);

            // Clear ABAP files state to prevent showing STTM file as ABAP file
            console.log('🧹 Clearing ABAP file state...');
//             setAbapFiles([]);
//             setUploadedAbapNames([]);

            // Clear timeout since request succeeded
            console.log('⏰ Clearing timeout...');
            clearTimeout(timeoutId);

            // Always go to ABAP upload step to give user option to upload ABAP files
//            console.log('➡️ Moving to ABAP upload step');
            console.log('📊 Current step before change:', currentStep);
            console.log('➡️ Starting SQL generation directly');
            await startProcessing(newSessionId);
//             console.log('📊 Target step (AppStep.UPLOAD_ABAP):', AppStep.UPLOAD_ABAP);
//             setCurrentStep(AppStep.UPLOAD_ABAP);
            console.log('📊 Current step after change:', currentStep);
            console.log('✅ handleStartSession completed successfully');
        } catch (error: any) {
            console.error('❌ Error in handleStartSession:', error);
            console.error('❌ Error name:', error.name);
            console.error('❌ Error stack:', error.stack);
            clearTimeout(timeoutId);
            setError(error.message || 'An unknown error occurred');
        } finally {
            console.log('🏁 Finally block: setting isLoading to false');
            setIsLoading(false);
        }
    };
    const startProcessing = async (sessionIdToUse: string) => {
        try {
            setCurrentStep(AppStep.PROCESSING);
            setIsProcessing(true);
            setProcessingStatus('processing');
            setLogs([]);

            await backendService.startProcessing(sessionIdToUse);
        } catch (error: any) {
            setIsProcessing(false);
            setError(error.message);
        }
    };

    const handleDownloadSql = async () => {
        if (!sessionId) return;
        try {
            const blob = await backendService.downloadSql(sessionId);
            downloadBlob(blob, 'sql');
            setIsDownloadMenuOpen(false);
        } catch (error) {
            console.error('Error downloading SQL:', error);
            setError('Failed to download SQL file');
        }
    };

    const handleDownloadCsv = async () => {
        if (!sessionId) return;
        try {
            const blob = await backendService.downloadCsv(sessionId);
            downloadBlob(blob, 'csv');
            setIsDownloadMenuOpen(false);
        } catch (error) {
            console.error('Error downloading CSV:', error);
            setError('Failed to download CSV file');
        }
    };

const handleDownloadExcel = async () => {
    console.log("📥 Download clicked");
    console.log("📥 sessionId:", sessionId);
    console.log("📥 selectedSheet:", selectedSource);

    if (!sessionId || !selectedSource) {
        console.warn("⚠️ Missing sessionId or selectedSheet");
        return;
    }

    try {
        const blob = await backendService.downloadExcel(
            sessionId,
            selectedSource
        );

        console.log("✅ Excel blob received");

        downloadBlob(blob, `${selectedSource}_sttm.xlsx`);
        setIsDownloadMenuOpen(false);

    } catch (error) {
        console.error("❌ Error downloading Excel:", error);
        setError("Failed to download Excel file");
    }
};

const handleDownloadExcelWorkbook = async () => {
    console.log("📥 Download Excel Workbook clicked");
    console.log("📥 sessionId:", sessionId);

    if (!sessionId) {
        console.warn("⚠️ Missing sessionId");
        return;
    }

    try {
        const blob = await backendService.downloadExcelWorkbook(sessionId);

        console.log("✅ Excel workbook blob received");

        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "sttm_all_transformations.xlsx";
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);

        setIsDownloadMenuOpen(false);

    } catch (error) {
        console.error("❌ Error downloading Excel workbook:", error);
        setError("Failed to download Excel workbook");
    }
};


 const downloadBlob = (blob: Blob, extension: string) => {
    const url = window.URL.createObjectURL(blob);

    const a = document.createElement("a");
    a.href = url;
    a.download = `downloaded_file.${extension}`;
    document.body.appendChild(a);
    a.click();
    a.remove();

    window.URL.revokeObjectURL(url);
};


    const handleReset = async () => {
        // Cleanup session if exists
        if (sessionId) {
            await backendService.cleanupSession(sessionId);
        }

        // Reset all state
        setCurrentStep(AppStep.UPLOAD_STTM);
        setSessionId(null);
        setSttmFile(null);
       // setAbapFiles([]);
        setUploadedSttmName('');
       //setUploadedAbapNames([]);
        setLogs([]);
        setIsProcessing(false);
        setProcessingStatus('initialized');
        setGeneratedSql('');
        setColumnTransformations([]);
        setFullJsonResult(null);
        setError(null);
        setIsLoading(false);
        setIsDownloadMenuOpen(false);
        setSelectedSource(''); // Reset source filter
    };
      const cleanedSelectedSheets = selectedSheets.map(sheet =>
  sheet.replace(/\.csv$/i, "")
);
    const renderStepContent = () => {
        switch (currentStep) {
            case AppStep.UPLOAD_STTM:
                return (
                    <div className="w-full max-w-lg mx-auto">
                        <h2 className="text-xl font-semibold text-slate-800 mb-2 text-center">Upload STTM File</h2>
                        <p className="text-slate-600 mb-6 text-center">
                            Start by uploading your Source-to-Target Mapping in CSV or Excel format.
                        </p>
                        {!backendHealthy && (
                            <div className="mb-4 p-4 bg-red-100 border border-red-400 text-red-700 rounded-lg">
                                <p className="font-semibold">Backend Server Not Available</p>
                                <p className="text-sm mt-1">
                                    Please start the backend server by running: <code className="bg-red-200 px-1 rounded">python frontend/backend_server.py</code>
                                </p>
                            </div>
                        )}
                        <FileUpload
                            onFilesUpload={handleSttmUpload}
                            acceptedTypes=".csv,.xlsx,.xls"
                            allowMultiple={false}
                            title="STTM File (.csv, .xlsx, .xls)"
                            description="Max file size: 16MB"
                        />

                        {uploadedSttmName && (
                            <div className="mt-4 p-3 bg-green-100 border border-green-400 text-green-700 rounded-lg">
                                <p className="text-sm">✅ File ready: <strong>{uploadedSttmName}</strong></p>
                            </div>
                        )}

                        <button
                            onClick={() => {
                                console.log('Button clicked!');
                                handleStartSession();
                            }}
                            disabled={!sttmFile || isLoading || !backendHealthy}
                            className="w-full mt-6 bg-orange-600 text-white font-bold py-3 px-4 rounded-lg hover:bg-orange-700 disabled:bg-slate-400 disabled:cursor-not-allowed transition-colors"
                        >
                            {isLoading ? 'Starting...' : 'Generate SQL'}
                        </button>
                    </div>
                );

            case AppStep.PROCESSING:
                return (
                    <div className="w-full max-w-4xl mx-auto">
                        <div className="text-center mb-8">
                            <div className="flex justify-center items-center mb-4">
                                <svg className="animate-spin h-10 w-10 text-orange-600" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                                </svg>
                            </div>
                            <h2 className="text-2xl font-semibold text-slate-800">Multi-Agent System at Work</h2>
                            <p className="text-slate-600 mt-2 mb-6">
                                Converting STTM mappings and ABAP routines to SQL using Azure OpenAI-powered agents.
                            </p>
                        </div>

                        <LogDisplay logs={logs} isProcessing={isProcessing} />

                        <div className="text-center mt-6">
                            <div className="text-sm text-slate-600">
                                Processing Status: <span className="font-semibold text-orange-600">{processingStatus}</span>
                            </div>
                        </div>
                    </div>
                );
            case AppStep.VIEW_SQL:
                return (
                    <div className="w-full max-w-6xl mx-auto">
                        <div className="mb-12">
                            <LogDisplay logs={logs} isProcessing={isProcessing} />
                        </div>
                        <div className="text-center mb-8">
                            <h2 className="text-2xl font-bold text-slate-800 mb-2">Conversion Complete!</h2>
                            <p className="text-slate-600 mb-6">
                                Your STTM has been successfully converted to SQL. Review the results below.
                            </p>

                            <div className="flex justify-center space-x-4 mb-8">
                                                    <button
                          onClick={() => {
    setIsExecutionConfirmed(false); // 🔒 lock again
    setShowFlowModal(true);
  }}
                        className="bg-purple-600 text-white font-bold py-2 px-6 rounded-lg hover:bg-purple-700 transition-colors h-12"
                    >
                        View Transformation to consolidate SQL
                    </button>
                                <div className="relative" ref={downloadMenuRef}>
                                    <button
                                        onClick={() => setIsDownloadMenuOpen(!isDownloadMenuOpen)}
                                        disabled={!isExecutionConfirmed}
          className={`px-4 py-2 rounded ${
            isExecutionConfirmed
              ? "inline-flex items-center bg-orange-600 text-white font-bold py-2 px-4 rounded-lg hover:bg-orange-700 transition-colors shadow-sm text-sm h-12"
              : " inline-flex items-center bg-gray-300 py-2 px-4 rounded-lg text-gray-500 cursor-not-allowed text-sm h-12"
          }`}

                                    >
                                        <DownloadIcon className="w-4 h-4 mr-2" />
                                        Download Results
                                        <ChevronDownIcon className="w-4 h-4 ml-2" />
                                    </button>
                                    
                                    {isDownloadMenuOpen && (
                                        <div className="absolute right-0 mt-2 w-48 bg-white rounded-lg shadow-xl border border-slate-100 z-50 animate-fadeIn">
                                            <div className="py-1">
<button
    onClick={handleDownloadExcel}
    className="w-full text-left px-4 py-2 text-sm text-slate-700 hover:bg-slate-50 hover:text-green-600 transition-colors flex items-center"
>
    <span className="w-6 font-mono text-xs text-slate-400 mr-2">XLS</span>
    Download Excel (Selected Sheet)
</button>

<button
    onClick={handleDownloadExcelWorkbook}
    className="w-full text-left px-4 py-2 text-sm text-slate-700 hover:bg-slate-50 hover:text-emerald-700 transition-colors flex items-center border-t border-slate-100"
>
    <span className="w-6 font-mono text-xs text-slate-400 mr-2">📚</span>
    Download Excel Workbook
</button>

<button
    onClick={handleDownloadSql}
    className="w-full text-left px-4 py-2 text-sm text-slate-700 hover:bg-slate-50 hover:text-blue-600 transition-colors flex items-center border-t border-slate-100"
>
    <span className="w-6 font-mono text-xs text-slate-400 mr-2">SQL</span>
    Download SQL
</button>

                                            </div>
                                        </div>
                                    )}
                                </div>
                                <button
                                    onClick={handleReset}
                                    className="bg-slate-600 text-white font-bold py-2 px-6 rounded-lg hover:bg-slate-700 transition-colors h-12"
                                >
                                    Start Over
                                </button>
                            </div>
                        </div>

                        {/* Column Transformations */}
                        <div className="mb-8">
                            <ColumnTransformations 
                                transformations={columnTransformations} 
                                onTransformationUpdate={handleTransformationUpdate}
                                isEditable={true}
                                selectedSource={selectedSource}
                                onSourceChange={setSelectedSource}
                                sessionId={sessionId || ''} 
                                    onSqlUpdate={(newSql) => {
                                        // This ensures the CodeBlock and the state stay in sync
                                        setGeneratedSql(newSql);
                                        setSqlOutputs(prev => ({
                                            ...prev,
                                            [selectedSource]: newSql
                                        }));
                                    }}
                            />
                        </div>

                        {/* Generated SQL */}
                        <div className="mb-8">
                            <div className="bg-white rounded-lg shadow-md border border-slate-200 overflow-hidden">
                                <div className="bg-slate-50 px-6 py-4 border-b border-slate-200">
                                    <h3 className="text-lg font-semibold text-slate-800 mb-1">
                                        Generated SQL Script
                                    </h3>
                                    <p className="text-sm text-slate-600">
                                        SQL script for sheet: <span className="font-bold text-orange-600">{selectedSource}</span>
                                    </p>
                                </div>
                                <div className="p-6">
                                    <CodeBlock code={generatedSql} />
                                </div>
                            </div>
                        </div>

                        {/* Processing Summary */}
                        <div className="bg-slate-50 rounded-lg p-6 border border-slate-200">
                            <h4 className="font-semibold text-slate-800 mb-3">Processing Summary</h4>
                            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-sm">
                                <div>
                                    <span className="font-medium text-slate-700">Input Files:</span>
                                    <div className="mt-1">
<div>
  📊 {
    (() => {
      const inputFile = fullJsonResult?.input_file;

      // Case 1: old behavior (string)
      if (typeof inputFile === 'string') {
        return inputFile.split('/').pop()?.replace(/^[a-f0-9\-]+_/, '');
      }

      // Case 2: new behavior (sheet → file map)
      if (inputFile && typeof inputFile === 'object') {
        const sheetFile = inputFile[selectedSource];
        if (typeof sheetFile === 'string') {
          return sheetFile.replace(/^[a-f0-9\-]+_/, '');
        }
      }

      // Fallback
      return uploadedSttmName;
    })()
  }
</div>
                                        {fullJsonResult?.orchestrator_state?.results?.sttm_definition?.mappings?.filter((m: any) => m.abap_routine).map((mapping: any, index: number) => (
                                            <div key={index}>⚙️ {mapping.abap_routine}</div>
                                        )) }
                                    </div>
                                </div>
                                <div>
                                    <span className="font-medium text-slate-700">Transformations:</span>
                                    <div className="mt-1">
                                        <div>📊 {columnTransformations.filter(t => t.mappingType === 'DIRECT').length} Direct</div>
                                        <div>📐 {columnTransformations.filter(t => t.mappingType === 'FORMULA').length} Formula</div>
                                        <div>⚙️ {columnTransformations.filter(t => t.mappingType === 'ROUTINE').length}  routines processed</div>
                                        <div>⚙️ {columnTransformations.filter(t => t.mappingType === 'NO_UPDATE').length}  No update</div>
                                        <div>⚙️ {columnTransformations.filter(t => t.mappingType === 'CONSTANT').length}  constant</div>
                                    </div>
                                </div>
                                <div>
                                    <span className="font-medium text-slate-700">Output:</span>
                                    <div className="mt-1">
                                            <div>📄 {(generatedSql || '').split('\n').length} lines of SQL</div>
                                            <div>🏗️ {columnTransformations.length} columns mapped</div>
                                        <div>📊 {fullJsonResult?.orchestrator_state?.results?.sttm_definition?.source_tables?.length || 0} source tables</div>
                                    </div>
                                </div>
                            </div>
                        </div>
{showFlowModal && (
  <div className="fixed inset-0 bg-black bg-opacity-50 flex justify-center items-center z-50">
    
    {/* Loader Overlay */}
    {isConsolidating && (
      <div className="absolute inset-0 bg-white bg-opacity-70 flex flex-col justify-center items-center z-50">
        <div className="animate-spin rounded-full h-16 w-16 border-t-4 border-orange-500 border-solid mb-4"></div>
        <p className="text-lg font-semibold text-gray-700">
          Consolidating SQL... Please wait
        </p>
      </div>
    )}

    <div className="bg-white w-[90%] h-[85vh] p-6 rounded-xl shadow-2xl relative flex flex-col">

      {/* ===== Header ===== */}
      <div className="flex justify-between items-center mb-4 border-b pb-3">
        <h3 className="text-xl font-semibold">
          Select Sheets for Transformation Flow
        </h3>

        {/* ❌ Close Button */}
        <button
          onClick={() => setShowFlowModal(false)}
          className="text-gray-500 hover:text-red-600 text-2xl font-bold"
        >
          &times;
        </button>
      </div>

      {/* ===== Content Area (Flex Left/Right) ===== */}
      <div className="flex flex-1 gap-6 overflow-hidden">

        {/* ===== LEFT: Drag & Order ===== */}
        <div className="w-1/2 flex flex-col overflow-auto">

          <p className="text-sm text-slate-600 mb-3">
            Drag sheets to define execution order. Top = First Execution.
          </p>

          <div className="border rounded-lg p-4 bg-slate-50 flex-1 overflow-auto">

            <DndContext
              sensors={sensors}
              collisionDetection={closestCenter}
              onDragEnd={(event) => {
                const { active, over } = event;
                if (active.id !== over?.id) {
                  const oldIndex = selectedSheets.indexOf(active.id as string);
                  const newIndex = selectedSheets.indexOf(over?.id as string);
                  setSelectedSheets(arrayMove(selectedSheets, oldIndex, newIndex));
                }
              }}
            >
              <SortableContext
                items={selectedSheets}
                strategy={verticalListSortingStrategy}
              >
                {selectedSheets.map((sheet, index) => (
                  <div key={sheet} className="flex items-center mb-2">
                    <span className="w-8 font-bold text-orange-600">
                      {index + 1}.
                    </span>

                    <SortableItem
                      id={sheet}
                      onRemove={(id) => {
                        setSelectedSheets(prev =>
                          prev.filter(sheet => sheet !== id)
                        );
                      }}
                    />
                  </div>
                ))}
              </SortableContext>
            </DndContext>

          </div>
        </div>

        {/* ===== RIGHT: React Flow Graph ===== */}
        
        <div className="w-1/2 border rounded-lg bg-white relative">
          {}
          {selectedSheets.length > 0 && (
            <ReactFlow
              nodes={buildFlowGraph().nodes}
              edges={buildFlowGraph().edges}
              fitView
            >
              <MiniMap />
              <Controls />
              <Background />
            </ReactFlow>
          )}

        </div>
      </div>

      {/* ===== Footer ===== */}
      <div className="mt-4 text-right border-t pt-4">

        <button
onClick={async () => {
  if (!sessionId) return;

  if (selectedSheets.length === 0) {
    alert("At least one sheet must be selected.");
    return;
  }

  try {
    setIsConsolidating(true);

    const startTime = Date.now();

    await backendService.setExecutionOrder(
      sessionId,
      selectedSheets
    );

    // ✅ Ensure loader shows at least 5 seconds
    const elapsed = Date.now() - startTime;
    const remainingTime = 5000 - elapsed;

    if (remainingTime > 0) {
      await new Promise(resolve => setTimeout(resolve, remainingTime));
    }

    setIsExecutionConfirmed(true);
    setShowFlowModal(false);

  } catch (error) {
    console.error("Execution order error:", error);
    alert("Failed to set execution order.");
  } finally {
    setIsConsolidating(false);
  }
}}

          className="bg-green-600 hover:bg-green-700 text-white px-6 py-2 rounded-lg shadow"
        >
          Confirm Execution Order
        </button>

      </div>

    </div>
  </div>
)}

                {/* 🔥 END FLOW MODAL 🔥 */}

                    </div>
                );
            default:
                return null;
        }
    };

const buildFlowGraph = (): { nodes: Node[]; edges: Edge[] } => {
  const nodes: Node[] = selectedSheets.map((sheet, index) => ({
    id: sheet,
    data: { label: `${index + 1}. ${sheet}` },
    position: { x: 250, y: index * 120 },
    style: {
      background: "#f97316",
      color: "white",
      padding: 10,
      borderRadius: 8,
      fontWeight: "bold",
      width: 200,
      textAlign: "center",
    },
  }));

  const edges: Edge[] = selectedSheets.slice(0, -1).map((sheet, index) => ({
    id: `${sheet}-${selectedSheets[index + 1]}`,
    source: sheet,
    target: selectedSheets[index + 1],
    animated: true,
    style: { stroke: "#334155", strokeWidth: 2 },
  }));

  return { nodes, edges };
};

    return (
        <div className="min-h-screen bg-slate-50 text-slate-900 font-sans flex flex-col">
            <header className="w-full bg-white border-b border-slate-200 px-8 py-5 flex items-center shadow-sm sticky top-0 z-20">
                 <div className="flex items-center">
                    <img 
                        src="https://awsmp-logos.s3.amazonaws.com/2e4b34ac-32d1-4bc3-9179-3d1d3bfbe918/aa9ebce872e4e56b6d13606a2f939d31.png" 
                        alt="Tiger Analytics" 
                        className="h-12 object-contain mr-6"
                    />
                 </div>
                <h1 className="text-2xl font-bold text-slate-800 tracking-tight border-l border-slate-300 pl-6">Modernize STTM (ABAP) to STTM (Databricks SQL)</h1>
            </header>

            <main className="w-full flex-grow flex flex-col items-center py-8 gap-8">
                <div className="w-full">
                    <Stepper 
                        currentStep={currentStep} 
                    //    abapSkipped={abapFiles.length === 0 && currentStep > AppStep.UPLOAD_ABAP} 
                        onStepClick={setCurrentStep}
                        disabled={isLoading || isProcessing}
                    />
                </div>

                {error && (
                    <div className="w-full max-w-4xl p-4 text-sm text-red-700 bg-red-100 border border-red-400 rounded-lg" role="alert">
                        <span className="font-bold">Error:</span> {error}
                    </div>
                )}

                <div className="bg-white p-8 rounded-xl shadow-md border border-slate-200 w-full max-w-6xl">
                    {renderStepContent()}
                </div>
            </main>

            <footer className="text-center text-sm text-slate-500 mt-12 pb-8">
                <p>&copy; {new Date().getFullYear()} Tiger Analytics Modernize STTM (ABAP) to STTM (Databricks SQL).</p>
            </footer>
        </div>
    );
};



