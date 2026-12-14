# Telegram Knowledge MCP Server

A multi-user Telegram integration that allows AI assistants to interact with Telegram accounts through the **Model Context Protocol (MCP)**. Built with Python, FastMCP, and Telethon, it enables assistants to retrieve messages, browse channels, access conversations, search contacts, find documents and images, manage Saved Messages, and send messages with explicit user confirmation.

The server supports persistent, encrypted Telegram sessions, allowing users to reconnect to their Telegram accounts without repeating authentication after every server restart.

## Features

- **Telegram Account Information:** Retrieve information about the authenticated Telegram account.
- **Channel Discovery:** List subscribed Telegram channels.
- **Channel Message Retrieval:** Fetch recent messages from selected channels.
- **Recent Message Retrieval:** Retrieve recent messages from unread channels and private contacts.
- **Chat Access:** Browse recent conversations and retrieve messages from individual chats.
- **Contact Management:** List Telegram contacts and search by name or username.
- **Controlled Message Sending:** Prepare messages and require explicit confirmation before sending.
- **OTP Authentication:** Authenticate Telegram accounts using phone numbers and verification codes.
- **Two-Factor Authentication:** Support Telegram 2FA when enabled.
- **Persistent Sessions:** Store encrypted Telegram session data in Supabase PostgreSQL.
- **Multi-user Support:** Maintain separate Telegram sessions for different authenticated users.
- **File and Image Search:** Search for documents and images in Telegram channels, private conversations, and Saved Messages.
- **File Retrieval:** Retrieve original Telegram documents and images.
- **Saved Messages Management:** Retrieve, search, and save text messages and files in Telegram Saved Messages.
- **File Forwarding and Uploading:** Forward existing Telegram media to Saved Messages or upload new files.
- **Permanent Disconnect:** Disconnect the Telegram client and delete the user's saved encrypted session.
- **Authorization Protection:** Prevent access to Telegram tools when the user is not authenticated.

## Available MCP Tools

The server exposes **16 MCP tools**, organized into the following categories.

### 1. Account and Authentication

| Tool | Description |
|---|---|
| `telegram_account` | Retrieve information about the authenticated Telegram account. |
| `telegram_login_status_check` | Check whether the Telegram account is connected and authorized. |
| `telegram_login_request_code` | Initiate Telegram authentication and request a verification code. |
| `telegram_login_complete` | Complete authentication using an OTP or 2FA password. |

### 2. Channels and Messages

| Tool | Description |
|---|---|
| `telegram_list_channels` | Retrieve the list of available Telegram channels. |
| `telegram_get_channel_messages` | Fetch recent messages from a specified channel. |
| `telegram_get_recent_messages` | Retrieve recent messages from unread channels and private contacts. |

### 3. Contacts and Conversations

| Tool | Description |
|---|---|
| `telegram_list_contacts` | Retrieve the user's Telegram contacts. |
| `telegram_search_contacts` | Search contacts by name or username. |
| `telegram_get_recent_chats` | Retrieve recent messages from a specific contact or conversation. |

### 4. Message Sending

| Tool | Description |
|---|---|
| `telegram_prepare_message` | Prepare a message and generate a confirmation preview. |
| `telegram_confirm_and_send` | Send a previously prepared message after confirmation. |

### 5. File and Image Operations

| Tool | Description |
|---|---|
| `search_telegram_files` | Search for documents and images in a channel, private conversation, or Saved Messages. Supports file-type and date filters. |
| `get_telegram_file` | Retrieve an original Telegram document or image using its message ID and chat identifier. |

### 6. Saved Messages

| Tool | Description |
|---|---|
| `saved_telegram_messages` | Retrieve, search, and save text messages or files in the user's Telegram Saved Messages. |

The `saved_telegram_messages` tool supports four actions:

- **get:** Retrieve recent messages from Saved Messages.
- **search:** Search saved messages using a text query.
- **save_text:** Save new text directly to Saved Messages.
- **save_file:** Save a file by forwarding existing Telegram media or uploading a new file.

File uploads use Base64-encoded data and support files up to 10 MB.

### 7. Account Disconnection

| Tool | Description |
|---|---|
| `telegram_disconnect_account` | Permanently disconnect Telegram and delete the user's saved encrypted session. |

## Architecture

The project uses a layered architecture to separate Telegram communication, authentication, session management, database operations, and tool execution.

```text
             AI Assistant / MCP Client
                       |
                       |
                 MCP Protocol
                       |
                       v
              FastMCP Server
              (server.py)
                       |
                       v
                Telegram Tools
                       |
          +------------+------------+
          |            |            |
          v            v            v
      Telethon     Session       Authentication
      Client       Manager       (WorkOS)
          |            |
          |            v
          |      Encryption Layer
          |            |
          |            v
          |      Supabase PostgreSQL
          |      (Encrypted Sessions)
          |
          v
      Telegram API
```

### How It Works

1. An AI assistant connects to the Telegram MCP server.
2. The authenticated user initiates Telegram login using their phone number.
3. Telegram sends a verification code to complete authentication.
4. The server establishes a Telethon client session.
5. The session is encrypted and stored in Supabase PostgreSQL.
6. Subsequent MCP requests retrieve the appropriate user's session and interact with Telegram.
7. The server returns structured results to the AI assistant.
8. The assistant can retrieve messages, search files, access Saved Messages, and perform other supported operations through the exposed MCP tools.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core programming language |
| FastMCP | MCP server implementation |
| Telethon | Telegram API integration |
| Supabase PostgreSQL | Persistent session storage |
| SQLAlchemy | Database operations and ORM |
| Cryptography | Encryption of Telegram session data |
| WorkOS AuthKit | User authentication and identity |
| FastMCP Cloud | Server deployment and hosting |

## Authentication and Session Management

The project separates application authentication from Telegram authentication.

**WorkOS Authentication**

WorkOS AuthKit provides the authenticated user identity used to isolate Telegram sessions between users.

**Telegram Authentication**

Telethon handles Telegram authentication through:

- Phone number verification.
- One-time password (OTP).
- Two-factor authentication (2FA), when enabled.

**Persistent Session Storage**

After successful authentication, the Telegram session is encrypted before being stored in Supabase PostgreSQL.

This allows users to retain their Telegram connection across server restarts without repeatedly requesting verification codes.

### Permanent Telegram Disconnection

The `telegram_disconnect_account` tool implements a permanent logout workflow.

When a user requests disconnection:

1. The active Telethon client is disconnected.
2. The saved encrypted Telegram session is deleted from Supabase.
3. Pending login information is cleared.
4. Pending message confirmation requests belonging to that user are cleared.
5. Subsequent Telegram tool requests are blocked until the user authenticates again.

**Important:** Deleting the stored session does not delete the user's Telegram account, messages, contacts, channels, or conversation history from Telegram. The user can authenticate again to regain access to their existing Telegram data.

## File and Image Management

The MCP server provides additional functionality for accessing Telegram media.

### Searching for Files

The `search_telegram_files` tool allows users to search for documents and images in:

- Telegram channels.
- Private conversations.
- Telegram Saved Messages.

Search filters include:

- File type: all, documents, or images.
- Date range.
- Result limit.

The search examines recent messages within the tool's configured retrieval window.

### Retrieving Files

The `get_telegram_file` tool retrieves the original file or image using its Telegram message ID.

It supports:
- Documents such as PDF files.
- Images shared as Telegram photos.
- Images shared as document attachments.

The tool returns file or image content through FastMCP rather than only returning message metadata.

### Managing Saved Messages

The `saved_telegram_messages` tool provides a unified interface for managing Telegram Saved Messages.

Users can:

- Retrieve recently saved messages.
- Search saved messages.
- Save new text.
- Forward existing Telegram files into Saved Messages.
- Upload new files into Saved Messages.

This makes Saved Messages useful as a personal collection of information and files accessible through an AI assistant.

**Note:** File upload currently supports a maximum size of 10 MB. New uploads are supplied as Base64-encoded file data.

## Project Structure

The following is the high-level structure of the MCP application.

```text
telegram_knowledge_assistant/
│
├── telegram_mcp/
│   ├── server.py
│   │
│   ├── core/
│   │   ├── connection.py
│   │   └── session_manager.py
│   │
│   ├── storage/
│   │   ├── database.py
│   │   ├── encryption.py
│   │   ├── models.py
│   │   └── repository.py
│   │
│   └── tools/
│       └── telegram_tools.py
│
├── .env
├── requirements.txt
└── README.md
```

Additional configuration and supporting files may be present in the repository.

## Installation and Setup

### Prerequisites

- Python 3.12 or compatible version.
- A Telegram account.
- Telegram API credentials.
- A Supabase project with PostgreSQL.
- WorkOS AuthKit configuration.
- A FastMCP-compatible MCP client.

### 1. Clone the Repository

```bash
git clone https://github.com/Siburajak98832/Telegram_mcp_server.git

cd Telegram_mcp_server
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a `.env` file in the project root.

Configure the following variables using your own credentials:

```env
TELEGRAM_API_ID=
TELEGRAM_API_HASH=

DATABASE_URL=

TELEGRAM_SESSION_ENCRYPTION_KEY=
TELEGRAM_SESSION_KEY_VERSION=v1

WORKOS_AUTHKIT_DOMAIN=

MCP_BASE_URL=
MCP_TRANSPORT=http
```

**Configuration notes:**

- `TELEGRAM_API_ID` and `TELEGRAM_API_HASH`: Obtain these from the Telegram developer portal.
- `DATABASE_URL`: Your Supabase PostgreSQL connection string.
- `TELEGRAM_SESSION_ENCRYPTION_KEY`: Encryption key used to protect stored Telegram sessions.
- `TELEGRAM_SESSION_KEY_VERSION`: Version identifier for the encryption key.
- `WORKOS_AUTHKIT_DOMAIN`: Your WorkOS AuthKit domain.
- `MCP_BASE_URL`: Public base URL of the deployed MCP server.
- `MCP_TRANSPORT`: Transport configuration.

Never commit your `.env` file, database credentials, Telegram API credentials, or encryption keys to GitHub.

**Important:** Keep the encryption key consistent with the one used to encrypt existing sessions. Changing it without a migration strategy can make previously stored sessions unreadable.

### 5. Run the MCP Server Locally

The server entrypoint is:

```text
telegram_mcp/server.py:mcp
```

For a local FastMCP CLI setup, use:

```bash
fastmcp run telegram_mcp/server.py:mcp
```

Configure your MCP client to use the appropriate transport and local server command.

## Deployment

The project is deployed using FastMCP Cloud.

**Deployment configuration:**

| Setting | Value |
|---|---|
| Platform | FastMCP Cloud |
| Branch | `main` |
| Entrypoint | `telegram_mcp/server.py:mcp` |
| Transport | HTTP |
| MCP Endpoint | `https://telegram-mcp-server.fastmcp.app/mcp` |

Deployment process:

1. Push the latest changes to the GitHub repository.
2. Configure the required environment variables in the deployment environment.
3. Ensure the deployment points to the `main` branch.
4. Set the entrypoint to `telegram_mcp/server.py:mcp`.
5. Deploy the application.
6. Connect the MCP endpoint to a compatible AI assistant.
7. Complete authentication and verify the available tools.

The server requires appropriate authentication before users can access protected Telegram functionality.

## Security Considerations

Security is an important part of the session-management workflow.

- Telegram sessions are encrypted before persistent storage.
- User identities are used to isolate Telegram sessions.
- Telegram authentication is handled through OTP and optional 2FA.
- Message sending requires an explicit confirmation step.
- Disconnected users cannot retrieve protected Telegram data.
- Permanent logout deletes the corresponding saved session.
- Credentials and encryption keys should be maintained as deployment secrets.

## Testing and Verification

The following functional checks were performed against the deployed MCP server:

| Test | Expected Behaviour | Result |
|---|---|---|
| Telegram authentication | Authenticate using OTP/2FA | Passed |
| Account information | Retrieve authenticated account details | Passed |
| Channel retrieval | Retrieve subscribed channels | Passed |
| Message retrieval | Fetch channel and chat messages | Passed |
| Contact retrieval | List and search contacts | Passed |
| Message preparation | Generate a confirmation preview | Passed |
| Message confirmation | Require confirmation before sending | Passed |
| Permanent disconnection | Delete the saved session | Passed |
| Login status after logout | Return `not_authorized` | Passed |
| Protected tool after logout | Block access to channel data | Passed |
| Reauthentication | Reconnect and regain Telegram access | Passed |
| MCP tool registration | Expose all 16 tools | Passed |
| File search and retrieval | Search Telegram files and retrieve media | Implemented; further testing ongoing |
| Saved Messages | Retrieve, search, and save text and files | Implemented; further testing ongoing |

These results represent functional verification, not a production-scale load or performance benchmark. Newly added file and Saved Messages functionality should be considered implemented but not fully verified until end-to-end testing is complete.

## Future Improvements

Potential areas for further development include:

- Advanced message search across historical conversations.
- More flexible message filtering by date, sender, and keywords.
- Pagination for large channel histories.
- Improved handling of Telegram API rate limits.
- Better error handling and recovery for interrupted authentication.
- Automated integration and security testing.
- More granular access controls for individual Telegram operations.
- Improved file search across larger message histories.

## Project Objective

The goal of this project is to make Telegram accessible to AI assistants through a standardized interface.

Instead of manually navigating Telegram to find channels, contacts, conversations, messages, and shared files, users can interact with their Telegram data through natural-language requests handled by MCP tools.

The project demonstrates the integration of **MCP, Telegram API automation, multi-user authentication, encrypted session persistence, file retrieval, Saved Messages management, and controlled communication workflows**.

---

**Built with Python, FastMCP, Telethon, and Supabase.**
