import json
import os
import urllib.request
import xml.etree.ElementTree as ET

import discord
from discord.ext import tasks
from dotenv import load_dotenv

# Loads bot token from .env file
load_dotenv()

# Settings 
NOTIFY_CHANNEL_ID = 1580914130641231982
YOUTUBE_CHANNEL_ID = "UC9fWgraO6Iv8cfRx6VO3dWA" # @wincesolstar
BLUESKY_HANDLE_ID = "wincesolstarsys.bsky.social" # @wincesolstar.bsky.social
CHECK_EVERY_MINUTES = 10

STATE_FILE = "seen.json"

intents = discord.Intents.defualt()
bot = discord.Client(intents=intents)

def load_seen():
    try:
        with open(STATE_FILE, "r", econding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return{}

def save_seen(state):
    with open(STATE_File, "w", econding="utf-8") as f:
        json.dump(state, f)

def fetch_url(url):
    req = urllib.request.Request(url, headers = {"User-Agent": "kurokenshi-bot/1.0"})
    with urllib.request.urlopen(req, timeout = 20) as response:
        return response.read()

def latest_youtube_video():
    """Returns (video_id, title, link) for the newest video, or None."""
    data = fetch_url(f"https://www.youtube.com/feeds/videos.xml?channel_id={YOUTUBE_CHANNEL_ID}")
    root = ET.fromstring(data)
    ns = 
    {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015"
    }    
    entry = root.find("atom:entry", ns)
    if entry is None:
        return None 
    video_id = entry.find("yt:videoId", ns).text
    title = entry.find("atom:title", ns).text
    link = entry.find("atom:link", ns).attrib["href"]
    return video_id, title, link

def latest_bluesk    