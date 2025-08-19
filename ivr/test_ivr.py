#!/usr/bin/env python3
"""
IVR Automation Testing Suite
Comprehensive testing for IVR navigation and DTMF functionality
"""

import asyncio
import json
import time
from typing import Dict, Any
import requests
import websockets
from loguru import logger
from ai_decision_engine import IVRDecisionEngine, IVRMenu, IVROption

class IVRTester:
    """Test suite for IVR automation functionality"""
    
    def __init__(self, base_url: str = "http://localhost:8000", ws_url: str = "ws://localhost:8001"):
        self.base_url = base_url
        self.ws_url = ws_url
        
    def test_decision_engine(self):
        """Test the AI decision engine with sample IVR menus"""
        
        print("\n🧠 Testing AI Decision Engine")
        print("=" * 50)
        
        # Mock decision engine (no API calls needed for basic testing)
        engine = MockDecisionEngine()
        
        test_cases = [
            {
                "transcript": "Press 1 for account balance, Press 2 for customer service, Press 3 for technical support",
                "goal": "Speak to customer service",
                "expected": "2"
            },
            {
                "transcript": "Press 1 for billing, Press 2 for sales, Press 3 for support",
                "goal": "Help with my bill",
                "expected": "1"
            },
            {
                "transcript": "Press 1 for English, Press 2 for Spanish, Press 3 to repeat this menu",
                "goal": "Continue in English",
                "expected": "1"
            }
        ]
        
        for i, case in enumerate(test_cases, 1):
            print(f"\nTest Case {i}:")
            print(f"Transcript: {case['transcript']}")
            print(f"Goal: {case['goal']}")
            
            # Parse menu
            menu = engine.parse_ivr_menu(case['transcript'])
            print(f"Options found: {len(menu.options)}")
            
            # Select best option
            selected, analysis = engine.select_best_option_sync(menu, case['goal'])
            
            print(f"Selected: {selected}")
            print(f"Expected: {case['expected']}")
            print(f"✅ PASS" if selected == case['expected'] else "❌ FAIL")
    
    def test_api_endpoints(self):
        """Test HTTP API endpoints"""
        
        print("\n🌐 Testing API Endpoints")
        print("=" * 50)
        
        # Test health check
        try:
            response = requests.get(f"{self.base_url}/")
            print(f"Health check: {response.status_code} - {'✅ PASS' if response.status_code == 200 else '❌ FAIL'}")
            if response.status_code == 200:
                print(f"Response: {response.json()}")
        except requests.RequestException as e:
            print(f"Health check: ❌ FAIL - {e}")
        
        # Test sessions endpoint
        try:
            response = requests.get(f"{self.base_url}/sessions")
            print(f"Sessions list: {response.status_code} - {'✅ PASS' if response.status_code == 200 else '❌ FAIL'}")
            if response.status_code == 200:
                data = response.json()
                print(f"Active sessions: {data.get('active_sessions', 0)}")
        except requests.RequestException as e:
            print(f"Sessions list: ❌ FAIL - {e}")
        
        # Test WebSocket info endpoint
        try:
            response = requests.get(f"{self.base_url}/websocket/info")
            print(f"WebSocket info: {response.status_code} - {'✅ PASS' if response.status_code == 200 else '❌ FAIL'}")
            if response.status_code == 200:
                data = response.json()
                print(f"Total connections: {data.get('total_connections', 0)}")
        except requests.RequestException as e:
            print(f"WebSocket info: ❌ FAIL - {e}")
    
    async def test_websocket_connection(self):
        """Test WebSocket connection and DTMF functionality"""
        
        print("\n🔌 Testing WebSocket Connection")
        print("=" * 50)
        
        test_session_id = f"test_{int(time.time())}"
        
        try:
            # Connect to WebSocket
            uri = f"{self.ws_url}/stream/{test_session_id}"
            print(f"Connecting to: {uri}")
            
            async with websockets.connect(uri) as websocket:
                print("✅ WebSocket connected successfully")
                
                # Send test messages
                test_messages = [
                    {"type": "start", "session_id": test_session_id},
                    {"type": "media", "media": {"payload": "dGVzdCBhdWRpbyBkYXRh"}},  # base64 test data
                    {"type": "dtmf", "digit": "1"}
                ]
                
                for msg in test_messages:
                    await websocket.send(json.dumps(msg))
                    print(f"Sent: {msg['type']}")
                    
                    # Wait a bit for processing
                    await asyncio.sleep(0.5)
                
                # Test DTMF via HTTP API
                print("\n📞 Testing DTMF via HTTP API")
                try:
                    response = requests.post(
                        f"{self.base_url}/websocket/{test_session_id}/dtmf",
                        json={"digit": "2"}
                    )
                    print(f"DTMF API: {response.status_code} - {'✅ PASS' if response.status_code == 200 else '❌ FAIL'}")
                    if response.status_code == 200:
                        print(f"Response: {response.json()}")
                except requests.RequestException as e:
                    print(f"DTMF API: ❌ FAIL - {e}")
                
                print("✅ WebSocket test completed")
                
        except Exception as e:
            print(f"❌ WebSocket test failed: {e}")
    
    def run_all_tests(self):
        """Run all test suites"""
        
        print("🧪 IVR Automation Test Suite")
        print("=" * 60)
        
        # Test decision engine
        self.test_decision_engine()
        
        # Test API endpoints
        self.test_api_endpoints()
        
        # Test WebSocket (async)
        asyncio.run(self.test_websocket_connection())
        
        print("\n" + "=" * 60)
        print("🏁 Testing completed!")

class MockDecisionEngine:
    """Mock decision engine for testing without API calls"""
    
    def parse_ivr_menu(self, transcript: str) -> IVRMenu:
        """Parse IVR menu from transcript"""
        
        options = []
        words = transcript.lower().split()
        
        i = 0
        while i < len(words):
            if words[i] == "press" and i + 1 < len(words):
                digit = words[i + 1]
                if digit.isdigit():
                    # Find description after "for"
                    description_start = i + 2
                    description_words = []
                    
                    j = description_start
                    while j < len(words):
                        if words[j] in ["press", "dial", "enter"]:
                            break
                        description_words.append(words[j])
                        j += 1
                    
                    if "for" in description_words:
                        for_index = description_words.index("for")
                        description = " ".join(description_words[for_index + 1:])
                    else:
                        description = " ".join(description_words)
                    
                    # Clean up description
                    description = description.replace(",", "").strip()
                    
                    if description:
                        options.append(IVROption(
                            digit=digit,
                            description=description,
                            raw_text=f"Press {digit} for {description}"
                        ))
                    
                    i = j
                else:
                    i += 1
            else:
                i += 1
        
        return IVRMenu(
            raw_transcript=transcript,
            options=options,
            menu_type="main_menu",
            confidence=0.9,
            parsed_at=str(time.time())
        )
    
    def select_best_option_sync(self, menu: IVRMenu, goal: str) -> tuple[str, Dict[str, Any]]:
        """Select best option using simple keyword matching"""
        
        goal_lower = goal.lower()
        best_option = None
        best_score = 0
        
        # Simple keyword scoring
        for option in menu.options:
            score = 0
            desc_lower = option.description.lower()
            
            # Customer service keywords
            if any(word in goal_lower for word in ["customer", "service", "support"]):
                if any(word in desc_lower for word in ["customer", "service", "support"]):
                    score += 100
            
            # Billing keywords
            if any(word in goal_lower for word in ["bill", "billing", "account", "payment"]):
                if any(word in desc_lower for word in ["billing", "account", "balance", "payment"]):
                    score += 100
            
            # Technical support keywords
            if any(word in goal_lower for word in ["technical", "tech", "help", "problem"]):
                if any(word in desc_lower for word in ["technical", "support", "help"]):
                    score += 100
            
            # Language selection
            if "english" in goal_lower and "english" in desc_lower:
                score += 100
            
            if score > best_score:
                best_score = score
                best_option = option.digit
        
        analysis = {
            "selected_digit": best_option,
            "confidence": 90 if best_score >= 100 else 50,
            "method": "keyword_matching",
            "options_count": len(menu.options)
        }
        
        return best_option, analysis

def main():
    """Main testing function"""
    
    # Create tester instance
    tester = IVRTester()
    
    # Run all tests
    tester.run_all_tests()

if __name__ == "__main__":
    main()