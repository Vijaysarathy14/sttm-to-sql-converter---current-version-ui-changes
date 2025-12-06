import React, { useEffect, useRef } from 'react';
import { LogEntry } from '../services/BackendService';

interface LogDisplayProps {
  logs: LogEntry[];
  isProcessing: boolean;
}

const LogDisplay: React.FC<LogDisplayProps> = ({ logs, isProcessing }) => {
  const logContainerRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom when new logs arrive
  useEffect(() => {
    if (logContainerRef.current) {
      logContainerRef.current.scrollTop = logContainerRef.current.scrollHeight;
    }
  }, [logs]);

  const getLogLevelColor = (level: string) => {
    switch (level) {
      case 'ERROR':
        return 'text-red-400';
      case 'WARNING':
        return 'text-yellow-400';
      case 'INFO':
      default:
        return 'text-green-400';
    }
  };

  const getLogLevelIcon = (level: string) => {
    switch (level) {
      case 'ERROR':
        return '❌';
      case 'WARNING':
        return '⚠️';
      case 'INFO':
      default:
        return '📋';
    }
  };

  const formatTimestamp = (timestamp: string) => {
    try {
      const date = new Date(timestamp);
      return date.toLocaleTimeString('en-US', {
        hour12: false,
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
      });
    } catch (error) {
      return timestamp;
    }
  };

  return (
    <div className="w-full max-w-4xl mx-auto">
      <div className="bg-slate-900 text-white font-mono text-sm rounded-lg shadow-inner border border-slate-700">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-2 bg-slate-800 rounded-t-lg border-b border-slate-700">
          <div className="flex items-center space-x-2">
            <div className="w-3 h-3 bg-red-500 rounded-full"></div>
            <div className="w-3 h-3 bg-yellow-500 rounded-full"></div>
            <div className="w-3 h-3 bg-green-500 rounded-full"></div>
            <span className="ml-2 text-slate-300 text-xs">STTM Conversion Logs</span>
          </div>
          <div className="flex items-center space-x-2">
            {isProcessing && (
              <>
                <div className="w-2 h-2 bg-green-400 rounded-full animate-pulse"></div>
                <span className="text-xs text-slate-400">Processing...</span>
              </>
            )}
            <span className="text-xs text-slate-500">{logs.length} entries</span>
          </div>
        </div>

        {/* Log content */}
        <div
          ref={logContainerRef}
          className="p-4 max-h-80 overflow-y-auto"
          style={{ minHeight: '200px' }}
        >
          {logs.length === 0 ? (
            <div className="text-slate-500 text-center py-8">
              <div className="mb-2">📋</div>
              <div>Waiting for processing to start...</div>
            </div>
          ) : (
            <div className="space-y-1">
              {logs.map((log, index) => (
                <div key={index} className="flex items-start space-x-2 py-1">
              
                  <span className="text-xs flex-shrink-0">
                    {getLogLevelIcon(log.level)}
                  </span>
                  <span className={`text-xs flex-grow ${getLogLevelColor(log.level)}`}>
                    {log.message}
                  </span>
                </div>
              ))}
            </div>
          )}

          {isProcessing && (
            <div className="flex items-center space-x-2 py-2">
              <span className="text-slate-500 text-xs w-20">
                {new Date().toLocaleTimeString('en-US', {
                  hour12: false,
                  hour: '2-digit',
                  minute: '2-digit',
                  second: '2-digit'
                })}
              </span>
              <span className="text-xs">📋</span>
              <span className="text-green-400 text-xs">
                Processing...
              </span>
              <div className="inline-block h-3 w-1 bg-green-400 animate-pulse ml-1" />
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-4 py-2 bg-slate-800 rounded-b-lg border-t border-slate-700">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Real-time processing logs</span>
            {logs.length > 0 && (
              <span>Last updated: {formatTimestamp(logs[logs.length - 1]?.timestamp || '')}</span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

export default LogDisplay;