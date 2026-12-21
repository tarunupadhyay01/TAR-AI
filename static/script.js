
let currentConversationId = null;

let recognition = null;
let isListening = false;


// CREATE NEW CONVERSATION
async function createConversation(title = "New Chat") {

    const response = await fetch("/api/conversations", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({ title: title })
    });

    const data = await response.json();

    if (!response.ok) {
        throw new Error(data.error || "Could not create chat");
    }

    currentConversationId = data.conversation_id;

    await loadChatHistory();

    return data.conversation_id;
}


// LOAD CHAT HISTORY
async function loadChatHistory() {

    try {
        const response = await fetch("/api/conversations");
        const chats = await response.json();

        if (!response.ok) {
            throw new Error("Could not load chat history");
        }

        const history = document.getElementById("chatHistory");
        history.innerHTML = "";

        chats.forEach(chat => {

            const item = document.createElement("div");
            item.className = "chat-history-item";

            // Chat title
            const title = document.createElement("span");
            title.className = "chat-title";
            title.textContent = chat.title;

            title.onclick = () => openChat(chat.id);

            // Action buttons
            const actions = document.createElement("div");
            actions.className = "chat-actions";

            // Rename button
            const renameBtn = document.createElement("button");
            renameBtn.textContent = "✏️";
            renameBtn.title = "Rename chat";

            renameBtn.onclick = async (event) => {
                event.stopPropagation();

                const newTitle = prompt("Enter new chat name:", chat.title);

                if (!newTitle || !newTitle.trim()) return;

                try {
                    const result = await fetch(
                        `/api/conversations/${chat.id}`,
                        {
                            method: "PATCH",
                            headers: {
                                "Content-Type": "application/json"
                            },
                            body: JSON.stringify({
                                title: newTitle.trim()
                            })
                        }
                    );

                    const data = await result.json();

                    if (!result.ok) throw new Error(data.error);

                    await loadChatHistory();

                } catch (error) {
                    alert(error.message);
                }
            };

            // Delete button
            const deleteBtn = document.createElement("button");
            deleteBtn.textContent = "🗑️";
            deleteBtn.title = "Delete chat";

            deleteBtn.onclick = async (event) => {
                event.stopPropagation();

                if (!confirm("Are you sure you want to delete this chat?")) {
                    return;
                }

                try {
                    const result = await fetch(
                        `/api/conversations/${chat.id}`,
                        { method: "DELETE" }
                    );

                    const data = await result.json();

                    if (!result.ok) throw new Error(data.error);

                    if (currentConversationId === chat.id) {
                        newChat();
                    }

                    await loadChatHistory();

                } catch (error) {
                    alert(error.message);
                }
            };

            actions.appendChild(renameBtn);
            actions.appendChild(deleteBtn);

            item.appendChild(title);
            item.appendChild(actions);

            history.appendChild(item);
        });

    } catch (error) {
        console.error("History error:", error);
    }
}



// OPEN OLD CONVERSATION
async function openChat(conversationId) {

    try {
        const response = await fetch(
            `/api/conversations/${conversationId}`
        );

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Could not open chat");
        }

        currentConversationId = conversationId;

        document.getElementById("messages").innerHTML = "";

        const welcome = document.getElementById("welcome");
        if (welcome) welcome.style.display = "none";

        data.messages.forEach(msg => {
            addMessage(msg.role, msg.content);
        });
        updatePrimaryButton();

    } catch (error) {
        alert(error.message);
    }
}


// SEND MESSAGE

async function sendMessage() {
    const input = document.getElementById("userInput");
    const message = input.value.trim();

    const fileInput = document.getElementById("fileUpload");
    const files = fileInput ? Array.from(fileInput.files) : [];

    if (!message && files.length === 0) return;

    const welcome = document.getElementById("welcome");
    if (welcome) welcome.style.display = "none";

    input.value = "";
    updatePrimaryButton();

    try {
        if (!currentConversationId) {
            await createConversation(
                message.substring(0, 35) || "File Analysis"
            );
        }

        const displayMessage = [
            message,
            ...files.map(file => "📎 " + file.name)
        ].filter(Boolean).join("\n");

        addMessage("user", displayMessage);

        const formData = new FormData();
        formData.append("message", message);
        formData.append("conversation_id", currentConversationId);

        files.forEach(file => {
            formData.append("files", file);
        });

        const response = await fetch("/api/chat", {
            method: "POST",
            body: formData
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Something went wrong");
        }

        addMessage("assistant", data.reply);

        if (fileInput) fileInput.value = "";

        uploadedFiles = [];

        const selectedFiles = document.getElementById("selectedFiles");
        if (selectedFiles) selectedFiles.textContent = "";

        await loadChatHistory();

    } 
     catch (error) {
        console.error("TAR AI API Error:", error);

        const errorMessage = error.message || "";

        if (
            errorMessage.includes("503") ||
            errorMessage.includes("UNAVAILABLE") ||
            errorMessage.includes("429") ||
            errorMessage.includes("high demand")
        ) {
            addMessage(
                "assistant",
                "TAR AI is temporarily busy. Please wait a few moments and try again."
            );
        } else {
            addMessage(
                "assistant",
                "Sorry, something went wrong. Please try again."
            );
        }
    }

}


// DISPLAY MESSAGE


function addMessage(role, text) {
    const chatBox = document.getElementById("messages");

    if (!chatBox) return;

    const messageDiv = document.createElement("div");
    messageDiv.className = "message " + role;

    if (
        role === "assistant" &&
        typeof marked !== "undefined" &&
        typeof DOMPurify !== "undefined"
    ) {
        const html = marked.parse(text);
        messageDiv.innerHTML = DOMPurify.sanitize(html);
    } else {
        messageDiv.textContent = text;
    }

    chatBox.appendChild(messageDiv);

    const chatArea = document.getElementById("chatArea");
    if (chatArea) {
        chatArea.scrollTop = chatArea.scrollHeight;
    }
}




// NEW CHAT
function newChat() {

    currentConversationId = null;

    document.getElementById("messages").innerHTML = "";

    const welcome = document.getElementById("welcome");

    if (welcome) welcome.style.display = "block";

    document.getElementById("userInput").value = "";
    updatePrimaryButton();
}


// SUGGESTIONS
function suggest(text) {

    document.getElementById("userInput").value = text;

    sendMessage();
}


// ENTER KEY
function handleKey(event) {

    if (event.key === "Enter" && !event.shiftKey) {

        event.preventDefault();

        sendMessage();
    }
}


// VOICE RECOGNITION
function startVoiceRecognition() {

    const SpeechRecognition =
        window.SpeechRecognition ||
        window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
        alert("Speech Recognition is not supported in this browser.");
        return;
    }

    if (isListening) {
        recognition.stop();
        return;
    }

    recognition = new SpeechRecognition();

    recognition.lang = "en-US";
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    const voiceBtn = document.getElementById("voiceBtn");
    const input = document.getElementById("userInput");

    recognition.onstart = () => {

        isListening = true;

        voiceBtn.textContent = "🔴";
        voiceBtn.title = "Listening...";
    };

    recognition.onresult = (event) => {

        const transcript = event.results[0][0].transcript;

        input.value = transcript;
        input.focus();
    };

    recognition.onerror = (event) => {

        console.error("Speech error:", event.error);

        alert("Voice error: " + event.error);
    };

    recognition.onend = () => {

        isListening = false;

        voiceBtn.textContent = "🎤";
        voiceBtn.title = "Speak";
    };

    try {
        recognition.start();
    } catch (error) {
        console.error(error);
    }
}


// LOAD HISTORY WHEN PAGE OPENS
document.addEventListener("DOMContentLoaded", () => {
    loadChatHistory();
});

let voiceSocket = null;
let visionAudio = null;
let visionRecognition = null;

function startVoiceCall() {
    const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
voiceSocket = new WebSocket(`${wsProtocol}//${window.location.host}/voice`);

    voiceSocket.onopen = () => {
        document.getElementById("callStatus").textContent =
            "VISION connected. Speak now!";

        document.getElementById("primaryActionBtn").style.display = "none";
        document.getElementById("endCallBtn").style.display = "inline-block";

        startVisionListening();
    };

    voiceSocket.onmessage = async (event) => {
        const data = JSON.parse(event.data);

        if (data.type === "response") {
            document.getElementById("callStatus").textContent =
                "VISION is speaking...";

            if (visionAudio) {
                visionAudio.pause();
            }

            const audioBytes = Uint8Array.from(
                atob(data.audio),
                c => c.charCodeAt(0)
            );

            const audioBlob = new Blob([audioBytes], {
                type: "audio/mpeg"
            });

            const audioUrl = URL.createObjectURL(audioBlob);
            visionAudio = new Audio(audioUrl);

            visionAudio.onended = () => {
                URL.revokeObjectURL(audioUrl);
                document.getElementById("callStatus").textContent =
                    "VISION is listening...";
            };

            await visionAudio.play();
        }

        if (data.type === "error") {
            document.getElementById("callStatus").textContent =
                data.message;
        }
    };

    voiceSocket.onerror = () => {
        document.getElementById("callStatus").textContent =
            "Voice connection error";
    };
}

function startVisionListening() {
    const SpeechRecognition =
        window.SpeechRecognition || window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
        document.getElementById("callStatus").textContent =
            "Speech recognition not supported. Use Chrome or Edge.";
        return;
    }

    visionRecognition = new SpeechRecognition();

    visionRecognition.lang = "hi-IN";
    visionRecognition.continuous = true;
    visionRecognition.interimResults = false;

    visionRecognition.onresult = (event) => {
        if (visionAudio && !visionAudio.paused) {
            visionAudio.pause();
            visionAudio.currentTime = 0;
        }

        const transcript =
            event.results[event.results.length - 1][0].transcript;

        if (voiceSocket && voiceSocket.readyState === WebSocket.OPEN) {
            voiceSocket.send(JSON.stringify({
                type: "text",
                message: transcript
            }));

            document.getElementById("callStatus").textContent =
                "You: " + transcript;
        }
    };

    visionRecognition.onerror = (event) => {
        document.getElementById("callStatus").textContent =
            "Mic error: " + event.error;
    };

    visionRecognition.onend = () => {
        if (voiceSocket && voiceSocket.readyState === WebSocket.OPEN) {
            try {
                visionRecognition.start();
            } catch (error) {}
        }
    };

    visionRecognition.start();
}


function endVoiceCall() {
    if (visionRecognition) {
        visionRecognition.stop();
    }

    if (visionAudio) {
        visionAudio.pause();
        visionAudio.currentTime = 0;
    }

    if (voiceSocket) {
        voiceSocket.close();
        voiceSocket = null;
    }

    const primaryButton = document.getElementById("primaryActionBtn");
    const primaryIcon = document.getElementById("primaryActionIcon");
    const endButton = document.getElementById("endCallBtn");
    const status = document.getElementById("callStatus");

    if (primaryButton) {
        primaryButton.style.display = "inline-block";
    }

    if (primaryIcon) {
        primaryIcon.textContent = "📞";
    }

    if (endButton) {
        endButton.style.display = "none";
    }

    if (status) {
        status.textContent = "VISION is ready";
    }

    updatePrimaryButton();
}


// TAR AI - PDF and Image Upload
const fileUpload = document.getElementById("fileUpload");
const selectedFiles = document.getElementById("selectedFiles");

let uploadedFiles = [];

if (fileUpload) {
    fileUpload.addEventListener("change", function () {
        uploadedFiles = Array.from(this.files);

        if (uploadedFiles.length === 0) {
            selectedFiles.textContent = "";
            return;
        }

        selectedFiles.textContent = uploadedFiles
            .map(file => file.name)
            .join(", ");

        console.log("Selected files:", uploadedFiles);
    });
}

// =====================================
// TAR AI - SMART CALL / SEND BUTTON
// =====================================

function updatePrimaryButton() {
    const input = document.getElementById("userInput");
    const fileInput = document.getElementById("fileUpload");
    const button = document.getElementById("primaryActionBtn");
    const icon = document.getElementById("primaryActionIcon");

    if (!input || !button || !icon) return;

    const hasText = input.value.trim().length > 0;
    const hasFiles = fileInput && fileInput.files.length > 0;

    if (hasText || hasFiles) {
        icon.textContent = "↑";
        button.title = "Send Message";
        button.classList.add("send-mode");
    } else {
        icon.textContent = "📞";
        button.title = "Talk to VISION";
        button.classList.remove("send-mode");
    }
}

function handlePrimaryAction() {
    const input = document.getElementById("userInput");
    const fileInput = document.getElementById("fileUpload");

    const hasText = input && input.value.trim().length > 0;
    const hasFiles = fileInput && fileInput.files.length > 0;

    if (hasText || hasFiles) {
        sendMessage();
    } else {
        startVoiceCall();
    }
}


// Update button when a file is selected
document.addEventListener("DOMContentLoaded", function () {
    const fileInput = document.getElementById("fileUpload");

    if (fileInput) {
        fileInput.addEventListener("change", updatePrimaryButton);
    }

    updatePrimaryButton();
});


// =====================================
// TAR AI - DARK / LIGHT MODE
// =====================================

function applyTheme(theme) {
    document.body.setAttribute("data-theme", theme);

    const button = document.getElementById("themeToggle");

    if (button) {
        button.textContent =
            theme === "dark" ? "☀️ Light Mode" : "🌙 Dark Mode";
    }
}

function toggleTheme() {
    const currentTheme =
        document.body.getAttribute("data-theme") || "dark";

    const newTheme =
        currentTheme === "dark" ? "light" : "dark";

    localStorage.setItem("tar-ai-theme", newTheme);

    applyTheme(newTheme);
}


// Restore saved theme
document.addEventListener("DOMContentLoaded", function () {
    const savedTheme = localStorage.getItem("tar-ai-theme") || "dark";
    applyTheme(savedTheme);
});
