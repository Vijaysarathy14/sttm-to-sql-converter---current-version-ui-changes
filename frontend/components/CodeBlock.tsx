
import React, { useState } from 'react';
import { ClipboardIcon, DownloadIcon, CheckCircleIcon } from './icons';

interface CodeBlockProps {
  code: string;
}

export const CodeBlock: React.FC<CodeBlockProps> = ({ code }) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleDownload = () => {
    const blob = new Blob([code], { type: 'text/sql' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'generated_script.sql';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="bg-slate-800 rounded-lg shadow-lg w-full relative">
      <div className="flex justify-between items-center px-4 py-2 bg-slate-900/50 rounded-t-lg">
        <span className="text-sm font-medium text-slate-300">Generated SQL Script</span>
        <div className="flex items-center space-x-2">
          <button
            onClick={handleCopy}
            className="flex items-center px-2 py-1 text-xs text-slate-300 bg-slate-700 hover:bg-slate-600 rounded transition-colors"
          >
            {copied ? <CheckCircleIcon className="w-4 h-4 mr-1 text-green-400" /> : <ClipboardIcon className="w-4 h-4 mr-1" />}
            {copied ? 'Copied!' : 'Copy'}
          </button>
          <button
            onClick={handleDownload}
            className="flex items-center px-2 py-1 text-xs text-slate-300 bg-slate-700 hover:bg-slate-600 rounded transition-colors"
          >
            <DownloadIcon className="w-4 h-4 mr-1" />
            Download
          </button>
        </div>
      </div>
      <pre className="p-4 text-sm text-white overflow-x-auto max-h-[60vh]">
        <code>{code}</code>
      </pre>
    </div>
  );
};
