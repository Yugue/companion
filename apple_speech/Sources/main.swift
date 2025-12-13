/**
 AppleSpeechService - High-quality on-device speech recognition

 Optimized for maximum accuracy with low latency using:
 - Optimal audio format (16kHz mono for speech)
 - Advanced noise reduction (high-pass filter + spectral gating)
 - Dictation-style recognition with punctuation
 - Task hints for conversational speech

 Usage:
   AppleSpeechService [--locale en-US] [--vocabulary word1,word2]
*/

import Foundation
import Speech
import AVFoundation
import Accelerate

// MARK: - Output Helper

func sendJSON(_ dict: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: dict, options: [.sortedKeys]),
          let json = String(data: data, encoding: .utf8) else { return }
    print(json)
    fflush(stdout)
}

func sendError(_ message: String) {
    sendJSON(["type": "error", "message": message])
}

// MARK: - Audio Processing

class AudioProcessor {
    // High-pass filter state (removes low-frequency rumble/noise)
    private var highPassState: Float = 0.0
    private let highPassAlpha: Float = 0.95  // Cutoff ~100Hz at 16kHz

    // Noise estimation
    private var noiseFloor: Float = 0.001
    private var noiseFloorSamples: [Float] = []
    private let noiseWindowSize = 100
    private var frameCount = 0

    // Pre-emphasis filter (boosts high frequencies for speech clarity)
    private var lastSample: Float = 0.0
    private let preEmphasis: Float = 0.97

    func processBuffer(_ buffer: AVAudioPCMBuffer) -> AVAudioPCMBuffer {
        guard let floatData = buffer.floatChannelData else { return buffer }

        let frameCount = Int(buffer.frameLength)
        let channelCount = Int(buffer.format.channelCount)

        for channel in 0..<channelCount {
            let samples = floatData[channel]

            // Calculate RMS for this buffer
            var rms: Float = 0
            vDSP_rmsqv(samples, 1, &rms, vDSP_Length(frameCount))

            // Update noise floor estimate during quiet periods
            updateNoiseFloor(rms: rms)

            for i in 0..<frameCount {
                var sample = samples[i]

                // 1. High-pass filter (remove DC offset and low rumble)
                let filteredSample = sample - highPassState
                highPassState = highPassAlpha * highPassState + (1 - highPassAlpha) * sample
                sample = filteredSample

                // 2. Pre-emphasis (boost high frequencies for speech clarity)
                let emphasized = sample - preEmphasis * lastSample
                lastSample = sample
                sample = emphasized

                // 3. Spectral noise gate with smooth transition
                let threshold = noiseFloor * 3.0  // 3x noise floor
                let absSample = abs(sample)

                if absSample < threshold {
                    // Smooth attenuation curve
                    let ratio = absSample / threshold
                    let gain = ratio * ratio * ratio  // Cubic curve for smooth transition
                    sample *= gain
                }

                samples[i] = sample
            }
        }

        self.frameCount += frameCount
        return buffer
    }

    private func updateNoiseFloor(rms: Float) {
        // Only update during first 0.5 seconds or when very quiet
        let isInitialCalibration = frameCount < 8000  // ~0.5s at 16kHz
        let isQuiet = rms < noiseFloor * 2.0

        if isInitialCalibration || isQuiet {
            noiseFloorSamples.append(rms)
            if noiseFloorSamples.count > noiseWindowSize {
                noiseFloorSamples.removeFirst()
            }

            // Use 10th percentile as noise floor
            if noiseFloorSamples.count >= 10 {
                let sorted = noiseFloorSamples.sorted()
                noiseFloor = max(0.001, sorted[sorted.count / 10])
            }
        }
    }

    func reset() {
        highPassState = 0.0
        lastSample = 0.0
        noiseFloor = 0.001
        noiseFloorSamples = []
        frameCount = 0
    }
}

// MARK: - Speech Recognition Service

class AppleSpeechService {
    private let speechRecognizer: SFSpeechRecognizer
    private let audioEngine = AVAudioEngine()
    private var recognitionRequest: SFSpeechAudioBufferRecognitionRequest?
    private var recognitionTask: SFSpeechRecognitionTask?
    private let audioProcessor = AudioProcessor()

    private let locale: Locale
    private var customVocabulary: [String] = []
    private var isListening = false
    private var lastPartialText = ""
    private let allowCloud: Bool

    // Audio format for optimal speech recognition (16kHz mono)
    private let targetSampleRate: Double = 16000.0
    private var converter: AVAudioConverter?

    init?(localeIdentifier: String = "en-US", allowCloud: Bool = false) {
        self.locale = Locale(identifier: localeIdentifier)
        self.allowCloud = allowCloud

        guard let recognizer = SFSpeechRecognizer(locale: locale) else {
            sendError("Speech recognizer not available for locale: \(localeIdentifier)")
            return nil
        }
        self.speechRecognizer = recognizer

        // Configure for maximum quality
        speechRecognizer.defaultTaskHint = .dictation  // Optimized for conversational speech

        if #available(macOS 13.0, *) {
            speechRecognizer.supportsOnDeviceRecognition = true
        }
    }

    func checkStatus() {
        let available = speechRecognizer.isAvailable
        var onDevice = false

        if #available(macOS 13.0, *) {
            onDevice = speechRecognizer.supportsOnDeviceRecognition
        }

        sendJSON([
            "type": "status",
            "available": available,
            "onDevice": onDevice,
            "locale": locale.identifier
        ])
    }

    func requestAuthorization(completion: @escaping (Bool) -> Void) {
        SFSpeechRecognizer.requestAuthorization { status in
            switch status {
            case .authorized:
                completion(true)
            case .denied:
                sendError("Speech recognition denied by user")
                completion(false)
            case .restricted:
                sendError("Speech recognition restricted on this device")
                completion(false)
            case .notDetermined:
                sendError("Speech recognition authorization not determined")
                completion(false)
            @unknown default:
                sendError("Unknown authorization status")
                completion(false)
            }
        }
    }

    func startListening() {
        guard !isListening else {
            sendError("Already listening")
            return
        }

        guard speechRecognizer.isAvailable else {
            sendError("Speech recognizer not available")
            return
        }

        // Cancel any existing task
        recognitionTask?.cancel()
        recognitionTask = nil

        // Create recognition request with quality settings
        recognitionRequest = SFSpeechAudioBufferRecognitionRequest()
        guard let request = recognitionRequest else {
            sendError("Failed to create recognition request")
            return
        }

        // Configure for high-quality dictation
        request.shouldReportPartialResults = true

        // Enable on-device recognition for privacy and speed (unless cloud fallback allowed)
        if #available(macOS 13.0, *) {
            request.requiresOnDeviceRecognition = !allowCloud
        }

        // Add punctuation for natural text
        if #available(macOS 13.0, *) {
            request.addsPunctuation = true
        }

        // Set task hint for better accuracy
        request.taskHint = .dictation

        // Add custom vocabulary
        if #available(macOS 14.0, *), !customVocabulary.isEmpty {
            request.contextualStrings = customVocabulary
        }

        // Reset audio processor
        audioProcessor.reset()

        // Get input node and its native format
        let inputNode = audioEngine.inputNode
        let nativeFormat = inputNode.outputFormat(forBus: 0)

        // Create optimal format for speech (16kHz mono Float32)
        guard let speechFormat = AVAudioFormat(
            commonFormat: .pcmFormatFloat32,
            sampleRate: targetSampleRate,
            channels: 1,
            interleaved: false
        ) else {
            sendError("Failed to create speech audio format")
            return
        }

        // Create converter if sample rates differ
        if nativeFormat.sampleRate != targetSampleRate {
            converter = AVAudioConverter(from: nativeFormat, to: speechFormat)
            if converter == nil {
                sendError("Failed to create audio converter")
                return
            }
        } else {
            converter = nil
        }

        lastPartialText = ""

        // Install tap with larger buffer for better quality
        inputNode.installTap(onBus: 0, bufferSize: 2048, format: nativeFormat) { [weak self] buffer, _ in
            guard let self = self else { return }

            // Convert to speech format if needed
            let processedBuffer: AVAudioPCMBuffer
            if let converter = self.converter {
                guard let convertedBuffer = self.convertBuffer(buffer, using: converter, to: speechFormat) else {
                    return
                }
                processedBuffer = self.audioProcessor.processBuffer(convertedBuffer)
            } else {
                processedBuffer = self.audioProcessor.processBuffer(buffer)
            }

            self.recognitionRequest?.append(processedBuffer)
        }

        // Prepare and start audio engine
        audioEngine.prepare()
        do {
            try audioEngine.start()
        } catch {
            sendError("Audio engine failed to start: \(error.localizedDescription)")
            inputNode.removeTap(onBus: 0)
            return
        }

        // Start recognition task
        recognitionTask = speechRecognizer.recognitionTask(with: request) { [weak self] result, error in
            guard let self = self else { return }

            var isFinal = false

            if let result = result {
                let text = result.bestTranscription.formattedString
                isFinal = result.isFinal

                // Only send if text changed or is final
                if text != self.lastPartialText || isFinal {
                    self.lastPartialText = text

                    // Calculate average confidence
                    var avgConfidence: Float = 0
                    let segments = result.bestTranscription.segments
                    if !segments.isEmpty {
                        avgConfidence = segments.reduce(0) { $0 + $1.confidence } / Float(segments.count)
                    }

                    var msg: [String: Any] = [
                        "type": isFinal ? "final" : "partial",
                        "text": text,
                        "timestamp": Date().timeIntervalSince1970,
                        "isFinal": isFinal,
                        "confidence": avgConfidence
                    ]

                    // Add word-level timing for final results
                    if isFinal && !segments.isEmpty {
                        var wordTimings: [[String: Any]] = []
                        for segment in segments {
                            wordTimings.append([
                                "word": segment.substring,
                                "start": segment.timestamp,
                                "duration": segment.duration,
                                "confidence": segment.confidence
                            ])
                        }
                        msg["segments"] = wordTimings
                    }

                    sendJSON(msg)
                }
            }

            if let error = error {
                let nsError = error as NSError
                // Ignore silence timeout errors (normal behavior)
                if nsError.domain != "kAFAssistantErrorDomain" || nsError.code != 1110 {
                    sendError("Recognition error: \(error.localizedDescription)")
                }
            }

            if isFinal || error != nil {
                self.cleanupRecognition()
            }
        }

        isListening = true
        sendJSON(["type": "listening"])
    }

    private func convertBuffer(_ buffer: AVAudioPCMBuffer, using converter: AVAudioConverter, to format: AVAudioFormat) -> AVAudioPCMBuffer? {
        let ratio = format.sampleRate / buffer.format.sampleRate
        let outputFrameCount = AVAudioFrameCount(Double(buffer.frameLength) * ratio)

        guard let outputBuffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: outputFrameCount) else {
            return nil
        }

        var error: NSError?
        let inputBlock: AVAudioConverterInputBlock = { _, outStatus in
            outStatus.pointee = .haveData
            return buffer
        }

        let status = converter.convert(to: outputBuffer, error: &error, withInputFrom: inputBlock)
        if status == .error {
            return nil
        }

        return outputBuffer
    }

    func stopListening() {
        guard isListening else { return }

        cleanupRecognition()
        sendJSON(["type": "stopped"])
    }

    private func cleanupRecognition() {
        if audioEngine.isRunning {
            audioEngine.stop()
        }

        let inputNode = audioEngine.inputNode
        inputNode.removeTap(onBus: 0)

        recognitionRequest?.endAudio()
        recognitionTask?.cancel()

        recognitionRequest = nil
        recognitionTask = nil
        converter = nil
        isListening = false
    }

    func setVocabulary(_ words: [String]) {
        customVocabulary = words
    }
}

// MARK: - Service Controller

class ServiceController {
    private var service: AppleSpeechService?
    private var shouldQuit = false
    private let localeIdentifier: String
    private let vocabulary: [String]
    private let allowCloud: Bool
    private var stdinSource: DispatchSourceRead?

    init(localeIdentifier: String, vocabulary: [String], allowCloud: Bool = false) {
        self.localeIdentifier = localeIdentifier
        self.vocabulary = vocabulary
        self.allowCloud = allowCloud
    }

    func run() {
        guard let svc = AppleSpeechService(localeIdentifier: localeIdentifier, allowCloud: allowCloud) else {
            exit(1)
        }
        self.service = svc
        svc.setVocabulary(vocabulary)

        let authSemaphore = DispatchSemaphore(value: 0)
        var authorized = false

        svc.requestAuthorization { success in
            authorized = success
            authSemaphore.signal()
        }

        let result = authSemaphore.wait(timeout: .now() + 10)
        if result == .timedOut {
            sendError("Authorization timed out")
            exit(1)
        }

        guard authorized else {
            exit(1)
        }

        sendJSON(["type": "ready"])

        let stdinQueue = DispatchQueue(label: "stdin", qos: .userInteractive)

        stdinSource = DispatchSource.makeReadSource(fileDescriptor: FileHandle.standardInput.fileDescriptor, queue: stdinQueue)
        stdinSource?.setEventHandler { [weak self] in
            guard let self = self else { return }

            guard let line = readLine() else {
                DispatchQueue.main.async {
                    self.shouldQuit = true
                    CFRunLoopStop(CFRunLoopGetMain())
                }
                return
            }

            self.handleLine(line)
        }
        stdinSource?.resume()

        CFRunLoopRun()

        stdinSource?.cancel()
        service?.stopListening()
    }

    private func handleLine(_ line: String) {
        guard let data = line.data(using: .utf8) else { return }

        do {
            guard let dict = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let command = dict["command"] as? String else {
                sendError("Invalid message format")
                return
            }

            DispatchQueue.main.async { [weak self] in
                self?.handleCommand(command, dict: dict)
            }
        } catch {
            sendError("Invalid JSON: \(error.localizedDescription)")
        }
    }

    private func handleCommand(_ command: String, dict: [String: Any]) {
        switch command.lowercased() {
        case "start":
            if let vocab = dict["vocabulary"] as? [String] {
                service?.setVocabulary(vocab)
            }
            service?.startListening()

        case "stop":
            service?.stopListening()

        case "status":
            service?.checkStatus()

        case "quit", "exit":
            service?.stopListening()
            shouldQuit = true
            CFRunLoopStop(CFRunLoopGetMain())

        default:
            sendError("Unknown command: \(command)")
        }
    }
}

// MARK: - Command Line Parsing

func parseArguments() -> (locale: String, vocabulary: [String], allowCloud: Bool) {
    var locale = "en-US"
    var vocabulary: [String] = []
    var allowCloud = false

    var i = 1
    while i < CommandLine.arguments.count {
        let arg = CommandLine.arguments[i]

        if arg == "--locale" && i + 1 < CommandLine.arguments.count {
            locale = CommandLine.arguments[i + 1]
            i += 2
        } else if arg == "--vocabulary" && i + 1 < CommandLine.arguments.count {
            vocabulary = CommandLine.arguments[i + 1].components(separatedBy: ",")
            i += 2
        } else if arg == "--allow-cloud" {
            allowCloud = true
            i += 1
        } else {
            i += 1
        }
    }

    return (locale, vocabulary, allowCloud)
}

// MARK: - Entry Point

let args = parseArguments()
let controller = ServiceController(localeIdentifier: args.locale, vocabulary: args.vocabulary,
                                    allowCloud: args.allowCloud)
controller.run()
