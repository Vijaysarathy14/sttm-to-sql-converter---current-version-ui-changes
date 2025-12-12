import React, { useState, useCallback } from "react";
import { FileIcon, UploadCloudIcon } from "./icons";

interface FileUploadProps {
  onFilesUpload: (files: File[]) => void;
  acceptedTypes: string;
  allowMultiple: boolean;
  title: string;
  description: string;
}

export const FileUpload: React.FC<FileUploadProps> = ({
  onFilesUpload,
  acceptedTypes,
  allowMultiple,
  title,
  description,
}) => {
  const [isDragging, setIsDragging] = useState(false);
  const [uploadedFiles, setUploadedFiles] = useState<File[]>([]);

  const acceptedExtensions = acceptedTypes
    .split(",")
    .map((x) => x.trim().toLowerCase());

  const isValidFile = (file: File): boolean => {
    return acceptedExtensions.some((ext) =>
      file.name.toLowerCase().endsWith(ext)
    );
  };

  const handleDragEnter = (e: React.DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  };

  const handleDragOver = (e: React.DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    e.stopPropagation();
  };

  const handleDrop = useCallback(
    (e: React.DragEvent<HTMLLabelElement>) => {
      e.preventDefault();
      e.stopPropagation();
      setIsDragging(false);

      const droppedFiles = Array.from(e.dataTransfer.files) as File[];

      const validFiles = droppedFiles.filter(isValidFile);

      if (allowMultiple) {
        const newFiles = [...uploadedFiles, ...validFiles];
        setUploadedFiles(newFiles);
        onFilesUpload(newFiles);
      } else if (validFiles.length > 0) {
        setUploadedFiles([validFiles[0]]);
        onFilesUpload([validFiles[0]]);
      }
    },
    [acceptedExtensions, allowMultiple, uploadedFiles, onFilesUpload]
  );

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []) as File[];

    if (files.length > 0) {
      const validFiles = files.filter(isValidFile);

      if (allowMultiple) {
        const newFiles = [...uploadedFiles, ...validFiles];
        setUploadedFiles(newFiles);
        onFilesUpload(newFiles);
      } else if (validFiles.length > 0) {
        setUploadedFiles([validFiles[0]]);
        onFilesUpload([validFiles[0]]);
      }
    }
  };

  const removeFile = (fileName: string) => {
    const filtered = uploadedFiles.filter((f) => f.name !== fileName);
    setUploadedFiles(filtered);
    onFilesUpload(filtered);
  };

  return (
    <div className="w-full">
      <label
        htmlFor="file-upload"
        className={`relative flex flex-col items-center justify-center w-full h-64 border-2 border-dashed rounded-lg cursor-pointer bg-white hover:bg-slate-50 transition-colors ${
          isDragging ? "border-orange-500" : "border-slate-300"
        }`}
        onDragEnter={handleDragEnter}
        onDragLeave={handleDragLeave}
        onDragOver={handleDragOver}
        onDrop={handleDrop}
      >
        <div className="flex flex-col items-center justify-center pt-5 pb-6">
          <UploadCloudIcon className="w-10 h-10 mb-3 text-slate-400" />
          <p className="mb-2 text-sm text-slate-500">
            <span className="font-semibold text-orange-600">
              Click to upload
            </span>{" "}
            or drag and drop
          </p>
          <p className="text-xs text-slate-500">{title}</p>
          <p className="text-xs text-slate-400">{description}</p>
        </div>

        <input
          id="file-upload"
          type="file"
          className="hidden"
          accept={acceptedTypes}
          multiple={allowMultiple}
          onChange={handleFileChange}
        />
      </label>

      {uploadedFiles.length > 0 && (
        <div className="mt-4">
          <h3 className="text-sm font-medium text-slate-700">
            Uploaded file(s):
          </h3>
          <ul className="mt-2 space-y-2">
            {uploadedFiles.map((file) => (
              <li
                key={file.name}
                className="flex items-center justify-between p-2 text-sm text-slate-800 bg-slate-100 rounded-md"
              >
                <div className="flex items-center">
                  <FileIcon className="w-5 h-5 mr-2 text-slate-500" />
                  <span>{file.name}</span>
                </div>
                <button
                  onClick={() => removeFile(file.name)}
                  className="text-red-500 hover:text-red-700 font-bold"
                >
                  &times;
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};
