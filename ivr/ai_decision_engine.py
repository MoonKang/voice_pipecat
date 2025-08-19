#!/usr/bin/env python3
"""
AI Decision Engine for IVR Navigation
Advanced AI-powered analysis for selecting optimal IVR menu options
"""

import re
import json
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
from enum import Enum
from datetime import datetime
from loguru import logger
import openai

class GoalType(Enum):
    """Predefined goal types for IVR navigation"""
    CUSTOMER_SERVICE = "customer_service"
    TECHNICAL_SUPPORT = "technical_support" 
    BILLING_ACCOUNT = "billing_account"
    SALES_INFO = "sales_info"
    GENERAL_INQUIRY = "general_inquiry"
    HUMAN_AGENT = "human_agent"

@dataclass
class IVROption:
    """Represents a single IVR menu option"""
    digit: str
    description: str
    raw_text: str
    confidence: float = 0.0
    relevance_score: int = 0

@dataclass
class IVRMenu:
    """Represents a complete IVR menu with options"""
    raw_transcript: str
    options: List[IVROption]
    menu_type: str
    confidence: float
    parsed_at: str

class IVRDecisionEngine:
    """
    Advanced AI decision engine for IVR menu navigation
    Uses multiple analysis techniques for optimal option selection
    """
    
    def __init__(self, openai_api_key: str, model: str = "gpt-4"):
        self.client = openai.OpenAI(api_key=openai_api_key)
        self.model = model
        
        # Keyword mappings for different goal types
        self.goal_keywords = {
            GoalType.CUSTOMER_SERVICE: {
                "high": ["customer service", "customer support", "representative", "agent", "speak to someone"],
                "medium": ["customer", "service", "support", "help", "assistance"],
                "low": ["talk", "speak", "human", "person"]
            },
            GoalType.TECHNICAL_SUPPORT: {
                "high": ["technical support", "tech support", "it support", "computer help"],
                "medium": ["technical", "tech", "support", "computer", "software", "hardware"],
                "low": ["help", "problem", "issue", "trouble"]
            },
            GoalType.BILLING_ACCOUNT: {
                "high": ["billing", "account", "payment", "balance", "invoice"],
                "medium": ["bill", "pay", "money", "charge", "statement"],
                "low": ["account", "information"]
            },
            GoalType.SALES_INFO: {
                "high": ["sales", "new service", "buy", "purchase", "order"],
                "medium": ["sale", "new", "pricing", "cost", "buy"],
                "low": ["information", "info"]
            }
        }
        
        # Common IVR patterns for parsing
        self.ivr_patterns = [
            r"press (?:(\d+)|(?:the )?(one|two|three|four|five|six|seven|eight|nine|zero)) (?:for|to) (.+?)(?:\.|,|;|$)",
            r"(?:dial|enter) (?:(\d+)|(?:the )?(one|two|three|four|five|six|seven|eight|nine|zero)) (?:for|to) (.+?)(?:\.|,|;|$)",
            r"(?:select|choose) (?:(\d+)|(?:the )?(one|two|three|four|five|six|seven|eight|nine|zero)) (?:for|to) (.+?)(?:\.|,|;|$)",
            r"(?:option|choice) (?:(\d+)|(?:the )?(one|two|three|four|five|six|seven|eight|nine|zero))[:\s]+(.+?)(?:\.|,|;|$)"
        ]
        
        # Number word to digit mapping
        self.word_to_digit = {
            "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
            "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
            "star": "*", "pound": "#", "hash": "#"
        }
    
    def classify_goal(self, goal_text: str) -> GoalType:
        """Classify the navigation goal into predefined types"""
        goal_lower = goal_text.lower()
        
        # Check for exact matches first
        if any(keyword in goal_lower for keyword in ["customer service", "customer support"]):
            return GoalType.CUSTOMER_SERVICE
        if any(keyword in goal_lower for keyword in ["technical support", "tech support"]):
            return GoalType.TECHNICAL_SUPPORT
        if any(keyword in goal_lower for keyword in ["billing", "account", "payment"]):
            return GoalType.BILLING_ACCOUNT
        if any(keyword in goal_lower for keyword in ["sales", "buy", "purchase"]):
            return GoalType.SALES_INFO
        if any(keyword in goal_lower for keyword in ["human", "person", "agent", "representative"]):
            return GoalType.HUMAN_AGENT
            
        return GoalType.GENERAL_INQUIRY
    
    def parse_ivr_menu(self, transcript: str) -> IVRMenu:
        """Parse IVR transcript into structured menu options"""
        options = []
        transcript_lower = transcript.lower()
        
        logger.info(f"Parsing IVR transcript: {transcript[:100]}...")
        
        # Try each pattern to extract options
        for pattern in self.ivr_patterns:
            matches = re.finditer(pattern, transcript_lower, re.IGNORECASE)
            
            for match in matches:
                digit_group = match.group(1)
                word_group = match.group(2)
                description = match.group(3).strip()
                
                # Convert word to digit if needed
                if digit_group:
                    digit = digit_group
                elif word_group:
                    digit = self.word_to_digit.get(word_group.lower(), word_group)
                else:
                    continue
                    
                if digit and description:
                    option = IVROption(
                        digit=digit,
                        description=description,
                        raw_text=match.group(0)
                    )
                    options.append(option)
        
        # Determine menu confidence based on options found
        confidence = min(len(options) * 0.3, 1.0)
        
        menu = IVRMenu(
            raw_transcript=transcript,
            options=options,
            menu_type="main_menu" if len(options) > 2 else "submenu",
            confidence=confidence,
            parsed_at=str(datetime.now())
        )
        
        logger.info(f"Parsed {len(options)} options with confidence {confidence}")
        return menu
    
    async def analyze_options_with_ai(self, menu: IVRMenu, goal: str) -> Dict[str, Any]:
        """Use OpenAI to analyze IVR options and recommend best choice"""
        
        if not menu.options:
            return {"error": "No options found in menu"}
        
        # Prepare options summary for AI
        options_text = "\n".join([
            f"Option {opt.digit}: {opt.description}"
            for opt in menu.options
        ])
        
        system_prompt = f"""You are an expert at navigating phone IVR systems. Your goal is to analyze IVR menu options and select the best one to reach the specified objective.

GOAL: {goal}

Analyze the following IVR menu options and provide your recommendation:

{options_text}

Respond with a JSON object containing:
- "selected_digit": the digit to press (string)
- "confidence": confidence level 0-100 (integer)  
- "reasoning": explanation for your choice (string)
- "alternatives": list of alternative options if primary fails (list)

Be precise and consider synonyms, related terms, and the most likely path to reach the goal."""
        
        try:
            response = await self.client.chat.completions.acreate(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"Menu transcript: {menu.raw_transcript}"}
                ],
                max_tokens=500,
                temperature=0.1
            )
            
            ai_response = response.choices[0].message.content.strip()
            
            # Parse JSON response
            try:
                analysis = json.loads(ai_response)
                logger.info(f"AI analysis: {analysis}")
                return analysis
            except json.JSONDecodeError:
                # Fallback: extract digit from response
                digit_match = re.search(r'"selected_digit":\s*"(\d+|\*|#)"', ai_response)
                if digit_match:
                    return {
                        "selected_digit": digit_match.group(1),
                        "confidence": 70,
                        "reasoning": "Extracted from AI response",
                        "alternatives": []
                    }
                    
        except Exception as e:
            logger.error(f"AI analysis failed: {e}")
            
        return {"error": f"AI analysis failed: {str(e)}"}
    
    def calculate_rule_based_score(self, option: IVROption, goal: str, goal_type: GoalType) -> int:
        """Calculate relevance score using rule-based matching"""
        score = 0
        description_lower = option.description.lower()
        goal_lower = goal.lower()
        
        # Exact goal phrase match (highest priority)
        if goal_lower in description_lower:
            score += 100
            
        # Keyword matching based on goal type
        if goal_type in self.goal_keywords:
            keywords = self.goal_keywords[goal_type]
            
            # High-value keywords
            for keyword in keywords["high"]:
                if keyword in description_lower:
                    score += 50
                    
            # Medium-value keywords  
            for keyword in keywords["medium"]:
                if keyword in description_lower:
                    score += 25
                    
            # Low-value keywords
            for keyword in keywords["low"]:
                if keyword in description_lower:
                    score += 10
        
        # Penalty for potentially wrong options
        negative_indicators = ["main menu", "repeat", "previous", "back"]
        for indicator in negative_indicators:
            if indicator in description_lower:
                score -= 20
                
        return max(score, 0)
    
    async def select_best_option(self, menu: IVRMenu, goal: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        """Select the best IVR option using combined AI and rule-based analysis"""
        
        if not menu.options:
            logger.warning("No options available for selection")
            return None
            
        goal_type = self.classify_goal(goal)
        logger.info(f"Classified goal as: {goal_type.value}")
        
        # Calculate rule-based scores
        for option in menu.options:
            option.relevance_score = self.calculate_rule_based_score(option, goal, goal_type)
            
        # Sort by rule-based score
        menu.options.sort(key=lambda x: x.relevance_score, reverse=True)
        
        # Get AI analysis
        ai_analysis = await self.analyze_options_with_ai(menu, goal)
        
        analysis_result = {
            "goal": goal,
            "goal_type": goal_type.value,
            "menu_confidence": menu.confidence,
            "options_analyzed": len(menu.options),
            "rule_based_top_choice": None,
            "ai_analysis": ai_analysis,
            "final_selection": None,
            "selection_method": None
        }
        
        # Rule-based top choice
        if menu.options:
            top_option = menu.options[0]
            analysis_result["rule_based_top_choice"] = {
                "digit": top_option.digit,
                "description": top_option.description,
                "score": top_option.relevance_score
            }
        
        # Determine final selection
        selected_digit = None
        
        if "selected_digit" in ai_analysis and not ai_analysis.get("error"):
            ai_digit = ai_analysis["selected_digit"]
            ai_confidence = ai_analysis.get("confidence", 0)
            
            # Validate AI choice exists in menu
            ai_option_exists = any(opt.digit == ai_digit for opt in menu.options)
            
            if ai_option_exists:
                if ai_confidence >= 80:
                    # High confidence AI choice
                    selected_digit = ai_digit
                    analysis_result["selection_method"] = "ai_high_confidence"
                elif menu.options and menu.options[0].digit == ai_digit:
                    # AI agrees with rule-based choice
                    selected_digit = ai_digit
                    analysis_result["selection_method"] = "ai_rule_consensus"
                elif menu.options and menu.options[0].relevance_score >= 50:
                    # Rule-based has high score, prefer it
                    selected_digit = menu.options[0].digit
                    analysis_result["selection_method"] = "rule_based_override"
                else:
                    # Use AI choice as backup
                    selected_digit = ai_digit
                    analysis_result["selection_method"] = "ai_backup"
            else:
                # AI chose invalid option, use rule-based
                if menu.options:
                    selected_digit = menu.options[0].digit
                    analysis_result["selection_method"] = "rule_based_fallback"
        else:
            # AI failed, use rule-based
            if menu.options:
                selected_digit = menu.options[0].digit
                analysis_result["selection_method"] = "rule_based_only"
        
        if selected_digit:
            analysis_result["final_selection"] = {
                "digit": selected_digit,
                "description": next((opt.description for opt in menu.options if opt.digit == selected_digit), "Unknown"),
                "confidence": ai_analysis.get("confidence", menu.confidence * 100) if "selected_digit" in ai_analysis else 70
            }
            
            logger.info(f"Selected option: {selected_digit} using method: {analysis_result['selection_method']}")
            return selected_digit, analysis_result
        
        logger.warning("No option could be selected")
        return None