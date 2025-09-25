#!/usr/bin/env python3
"""
GitHub Operations Microservice
Handles all GitHub API operations for deployment automation
"""

from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional, Dict, List, Any
import requests
import json
import os
import logging
from datetime import datetime
import base64

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="GitHub Operations Service",
    description="Microservice for GitHub API operations",
    version="1.0.1"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration
GITHUB_API_URL = "https://api.github.com"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

# Pydantic models
class RepoCreateRequest(BaseModel):
    name: str = Field(..., description="Repository name")
    description: Optional[str] = Field(None, description="Repository description")
    private: bool = Field(True, description="Whether repository should be private")
    auto_init: bool = Field(True, description="Initialize with README")

class FileCreateRequest(BaseModel):
    owner: str = Field(..., description="Repository owner")
    repo: str = Field(..., description="Repository name")
    path: str = Field(..., description="File path")
    content: str = Field(..., description="File content")
    message: str = Field(..., description="Commit message")
    branch: str = Field("main", description="Branch name")

class FileUpdateRequest(BaseModel):
    owner: str = Field(..., description="Repository owner")
    repo: str = Field(..., description="Repository name")
    path: str = Field(..., description="File path")
    content: str = Field(..., description="New file content")
    message: str = Field(..., description="Commit message")
    branch: str = Field("main", description="Branch name")
    sha: Optional[str] = Field(None, description="File SHA (will be fetched if not provided)")

class WebhookCreateRequest(BaseModel):
    owner: str = Field(..., description="Repository owner")
    repo: str = Field(..., description="Repository name")
    url: str = Field(..., description="Webhook URL")
    events: List[str] = Field(["push"], description="Events to trigger webhook")
    secret: Optional[str] = Field(None, description="Webhook secret")

class RepoResponse(BaseModel):
    id: int
    name: str
    full_name: str
    html_url: str
    clone_url: str
    ssh_url: str
    private: bool

class FileResponse(BaseModel):
    sha: str
    path: str
    message: str
    url: str

# GitHub API client
class GitHubClient:
    def __init__(self, token: str):
        self.token = token
        self.headers = {
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github.v3+json",
            "Content-Type": "application/json"
        }
    
    def make_request(self, method: str, endpoint: str, data: Dict = None) -> Dict:
        """Make HTTP request to GitHub API"""
        url = f"{GITHUB_API_URL}{endpoint}"
        
        try:
            response = requests.request(method, url, headers=self.headers, json=data)
            response.raise_for_status()
            
            return response.json() if response.content else {}
            
        except requests.exceptions.RequestException as e:
            logger.error(f"GitHub API request failed: {e}")
            if hasattr(e, 'response') and e.response is not None:
                try:
                    error_detail = e.response.json()
                    raise HTTPException(status_code=e.response.status_code, detail=error_detail)
                except:
                    raise HTTPException(status_code=e.response.status_code, detail=str(e))
            else:
                raise HTTPException(status_code=500, detail=f"GitHub API error: {str(e)}")

# Dependency injection
def get_github_client() -> GitHubClient:
    return GitHubClient(GITHUB_TOKEN)

@app.get("/")
async def root():
    """Health check endpoint"""
    return {
        "service": "GitHub Operations Service",
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "1.0.1"
    }

@app.post("/repos/create", response_model=RepoResponse)
async def create_repository(
    request: RepoCreateRequest,
    client: GitHubClient = Depends(get_github_client)
):
    """Create a new GitHub repository"""
    
    logger.info(f"Creating repository: {request.name}")
    
    data = {
        "name": request.name,
        "private": request.private,
        "auto_init": request.auto_init
    }
    
    if request.description:
        data["description"] = request.description
    
    try:
        result = client.make_request("POST", "/user/repos", data)
        
        logger.info(f"Repository created successfully: {result['full_name']}")
        
        return RepoResponse(
            id=result["id"],
            name=result["name"],
            full_name=result["full_name"],
            html_url=result["html_url"],
            clone_url=result["clone_url"],
            ssh_url=result["ssh_url"],
            private=result["private"]
        )
        
    except HTTPException as e:
        if e.status_code == 422:
            # Check if the error is due to the repository already existing
            if "name already exists" in str(e.detail):
                logger.warning(f"Repository {request.name} already exists. Attempting to fetch its information.")
                try:
                    # Fetch the existing repository's information
                    existing_repo = client.make_request("GET", f"/repos/{result["owner"]["login"]}/{request.name}")
                    return RepoResponse(
                        id=existing_repo["id"],
                        name=existing_repo["name"],
                        full_name=existing_repo["full_name"],
                        html_url=existing_repo["html_url"],
                        clone_url=existing_repo["clone_url"],
                        ssh_url=existing_repo["ssh_url"],
                        private=existing_repo["private"]
                    )
                except Exception as fetch_e:
                    logger.error(f"Failed to fetch existing repository: {fetch_e}")
                    raise HTTPException(status_code=500, detail="Repository already exists, but failed to fetch its information.")
        logger.error(f"Failed to create repository: {e}")
        raise
    except Exception as e:
        logger.error(f"An unexpected error occurred: {e}")
        raise

@app.get("/repos/{owner}/{repo}")
async def get_repository(
    owner: str,
    repo: str,
    client: GitHubClient = Depends(get_github_client)
):
    """Get repository information"""
    
    try:
        result = client.make_request("GET", f"/repos/{owner}/{repo}")
        
        return {
            "id": result["id"],
            "name": result["name"],
            "full_name": result["full_name"],
            "html_url": result["html_url"],
            "clone_url": result["clone_url"],
            "ssh_url": result["ssh_url"],
            "private": result["private"],
            "created_at": result["created_at"],
            "updated_at": result["updated_at"],
            "default_branch": result["default_branch"]
        }
        
    except Exception as e:
        logger.error(f"Failed to get repository: {e}")
        raise

@app.post("/repos/{owner}/{repo}/files", response_model=FileResponse)
async def create_file(
    owner: str,
    repo: str,
    request: FileCreateRequest,
    client: GitHubClient = Depends(get_github_client)
):
    """Create a new file in repository"""
    
    logger.info(f"Creating file: {request.path} in {owner}/{repo}")
    
    # Encode content to base64
    content_encoded = base64.b64encode(request.content.encode()).decode()
    
    data = {
        "message": request.message,
        "content": content_encoded,
        "branch": request.branch
    }
    
    try:
        result = client.make_request("PUT", f"/repos/{owner}/{repo}/contents/{request.path}", data)
        
        logger.info(f"File created successfully: {request.path}")
        
        return FileResponse(
            sha=result["content"]["sha"],
            path=result["content"]["path"],
            message=request.message,
            url=result["content"]["html_url"]
        )
        
    except Exception as e:
        logger.error(f"Failed to create file: {e}")
        raise

@app.put("/repos/{owner}/{repo}/files", response_model=FileResponse)
async def update_file(
    owner: str,
    repo: str,
    request: FileUpdateRequest,
    client: GitHubClient = Depends(get_github_client)
):
    """Update an existing file in repository"""
    
    logger.info(f"Updating file: {request.path} in {owner}/{repo}")
    
    # Get current file SHA if not provided
    sha = request.sha
    if not sha:
        try:
            file_info = client.make_request("GET", f"/repos/{owner}/{repo}/contents/{request.path}")
            sha = file_info["sha"]
        except Exception as e:
            logger.error(f"Failed to get file SHA: {e}")
            raise HTTPException(status_code=404, detail="File not found or SHA required")
    
    # Encode content to base64
    content_encoded = base64.b64encode(request.content.encode()).decode()
    
    data = {
        "message": request.message,
        "content": content_encoded,
        "sha": sha,
        "branch": request.branch
    }
    
    try:
        result = client.make_request("PUT", f"/repos/{owner}/{repo}/contents/{request.path}", data)
        
        logger.info(f"File updated successfully: {request.path}")
        
        return FileResponse(
            sha=result["content"]["sha"],
            path=result["content"]["path"],
            message=request.message,
            url=result["content"]["html_url"]
        )
        
    except Exception as e:
        logger.error(f"Failed to update file: {e}")
        raise

@app.get("/repos/{owner}/{repo}/files/{path:path}")
async def get_file(
    owner: str,
    repo: str,
    path: str,
    client: GitHubClient = Depends(get_github_client)
):
    """Get file content from repository"""
    
    try:
        result = client.make_request("GET", f"/repos/{owner}/{repo}/contents/{path}")
        
        # Decode content from base64
        content = base64.b64decode(result["content"]).decode()
        
        return {
            "sha": result["sha"],
            "path": result["path"],
            "content": content,
            "size": result["size"],
            "url": result["html_url"]
        }
        
    except Exception as e:
        logger.error(f"Failed to get file: {e}")
        raise

@app.post("/repos/{owner}/{repo}/webhooks")
async def create_webhook(
    owner: str,
    repo: str,
    request: WebhookCreateRequest,
    client: GitHubClient = Depends(get_github_client)
):
    """Create a webhook for repository"""
    
    logger.info(f"Creating webhook for {owner}/{repo} -> {request.url}")
    
    data = {
        "config": {
            "url": request.url,
            "content_type": "json"
        },
        "events": request.events,
        "active": True
    }
    
    if request.secret:
        data["config"]["secret"] = request.secret
    
    try:
        result = client.make_request("POST", f"/repos/{owner}/{repo}/hooks", data)
        
        logger.info(f"Webhook created successfully: {result['id']}")
        
        return {
            "id": result["id"],
            "url": result["config"]["url"],
            "events": result["events"],
            "active": result["active"],
            "created_at": result["created_at"]
        }
        
    except Exception as e:
        logger.error(f"Failed to create webhook: {e}")
        raise

@app.get("/repos/{owner}/{repo}/commits")
async def get_commits(
    owner: str,
    repo: str,
    branch: str = "main",
    per_page: int = 10,
    client: GitHubClient = Depends(get_github_client)
):
    """Get recent commits from repository"""
    
    try:
        result = client.make_request("GET", f"/repos/{owner}/{repo}/commits?sha={branch}&per_page={per_page}")
        
        commits = []
        for commit in result:
            commits.append({
                "sha": commit["sha"],
                "message": commit["commit"]["message"],
                "author": commit["commit"]["author"]["name"],
                "date": commit["commit"]["author"]["date"],
                "url": commit["html_url"]
            })
        
        return {
            "commits": commits,
            "total": len(commits)
        }
        
    except Exception as e:
        logger.error(f"Failed to get commits: {e}")
        raise

@app.get("/user")
async def get_user_info(client: GitHubClient = Depends(get_github_client)):
    """Get authenticated user information"""
    
    try:
        result = client.make_request("GET", "/user")
        
        return {
            "login": result.get("login", "unknown"),
            "id": result.get("id", 0),
            "name": result.get("name"),
            "email": result.get("email"),
            "public_repos": result.get("public_repos", 0),
            "private_repos": result.get("total_private_repos", 0),
            "created_at": result.get("created_at")
        }
        
    except Exception as e:
        logger.error(f"Failed to get user info: {e}")
        raise

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8002))
    uvicorn.run(app, host="0.0.0.0", port=port)

