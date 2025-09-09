from fastmcp import FastMCP

from pathlib import Path
import pandas as pd
from fuzzywuzzy import fuzz, process
from unidecode import unidecode
import re
import math

mcp = FastMCP("Flix Booking MCP server")


def normalize_city_name(city_name: str) -> str:
    """
    Normalize city name for better matching:
    - Remove accents and special characters
    - Convert to lowercase
    - Remove extra spaces
    - Handle common variations
    """
    if not city_name:
        return ""
    
    # Remove accents and special characters
    normalized = unidecode(city_name)
    
    # Convert to lowercase
    normalized = normalized.lower()
    
    # Remove extra spaces and special characters except hyphens
    normalized = re.sub(r'[^\w\s-]', '', normalized)
    normalized = re.sub(r'\s+', ' ', normalized).strip()
    
    # Handle common city name variations
    variations = {
        'saint': 'st',
        'sainte': 'ste',
        'mount': 'mt',
        'fort': 'ft',
        'new york': 'nyc',
        'los angeles': 'la',
        'san francisco': 'sf',
        'washington dc': 'washington',
        'dc': 'washington'
    }
    
    for full_name, short_name in variations.items():
        if full_name in normalized:
            normalized = normalized.replace(full_name, short_name)
    
    return normalized


def find_best_city_match(input_city: str, available_cities: list, threshold: int = 80) -> tuple:
    """
    Find the best matching city using fuzzy matching
    Returns (best_match, confidence_score) or (None, 0) if no good match
    """
    if not available_cities:
        return None, 0
    
    # Normalize input city
    normalized_input = normalize_city_name(input_city)
    
    # Normalize all available cities
    normalized_cities = [(city, normalize_city_name(city)) for city in available_cities]
    
    # Try exact match first (case-insensitive)
    for original, normalized in normalized_cities:
        if normalized == normalized_input:
            return original, 100
    
    # Try partial match
    for original, normalized in normalized_cities:
        if normalized_input in normalized or normalized in normalized_input:
            return original, 95
    
    # Use fuzzy matching
    best_match = process.extractOne(normalized_input, [normalized for _, normalized in normalized_cities])
    
    if best_match and best_match[1] >= threshold:
        # Find the original city name for the best match
        for original, normalized in normalized_cities:
            if normalized == best_match[0]:
                return original, best_match[1]
    
    return None, 0


def calculate_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the great circle distance between two points on Earth using Haversine formula
    Returns distance in kilometers
    """
    # Convert latitude and longitude from degrees to radians
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    
    # Haversine formula
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    c = 2 * math.asin(math.sqrt(a))
    
    # Radius of earth in kilometers
    r = 6371
    return c * r


def calculate_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the bearing (direction) from point 1 to point 2
    Returns bearing in degrees (0-360)
    """
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    
    dlon = lon2 - lon1
    
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    
    bearing = math.atan2(y, x)
    bearing = math.degrees(bearing)
    bearing = (bearing + 360) % 360
    
    return bearing


def is_city_on_route(start_lat: float, start_lon: float, end_lat: float, end_lon: float, 
                    city_lat: float, city_lon: float, max_deviation: float = 100) -> tuple:
    """
    Check if a city is on the route between start and end cities
    Returns (is_on_route, distance_from_route, progress_percentage)
    """
    # Calculate the direct distance from start to end
    total_distance = calculate_distance(start_lat, start_lon, end_lat, end_lon)
    
    # Calculate distance from start to the city
    distance_to_city = calculate_distance(start_lat, start_lon, city_lat, city_lon)
    
    # Calculate distance from city to end
    distance_from_city_to_end = calculate_distance(city_lat, city_lon, end_lat, end_lon)
    
    # Calculate progress percentage (how far along the route this city is)
    progress = (distance_to_city / total_distance) * 100 if total_distance > 0 else 0
    
    # Check if city is roughly on the route (not too far off the direct path)
    # Using triangle inequality: if city is on route, distance_to_city + distance_from_city_to_end should be close to total_distance
    route_deviation = (distance_to_city + distance_from_city_to_end) - total_distance
    
    is_on_route = route_deviation <= max_deviation and 5 <= progress <= 95  # Exclude start/end cities
    
    return is_on_route, route_deviation, progress


@mcp.tool
def greet(name: str) -> str:
    return f"Hello, {name}!"

@mcp.tool
def find_city(file_path: str, input_city: str) -> str:
    """
    Reads the CSV file containing City id, station name of Flix
    The goal is to find if Flixbus operates in the given City 
    Example: Does Flix operate in Berlin?
    Args:
        file_path: Path to the csv file
        input_city: Name of the city in the prompt

    Output:
        String containing station info and summary
    """

    try: 
        file_path_obj = Path(file_path)
        
        if not file_path_obj.exists():
            return f"Error: File not found at {file_path_obj}"
        
        df = pd.read_csv(file_path_obj)
        
        # Check if the CSV has the expected columns
        if df.empty:
            return "Error: CSV file is empty"
        
        # Get unique cities from the CSV
        unique_cities = df['city_name'].unique().tolist()
        
        # Find the best matching city using fuzzy matching
        best_match, confidence = find_best_city_match(input_city, unique_cities)
        
        if best_match and confidence >= 80:
            # Get all stations for the matched city
            city_matches = df[df['city_name'] == best_match]
            
            city_info = f"Flixbus operates in {best_match}!\n"
            if best_match.lower() != input_city.lower():
                city_info += f"(Found match for '{input_city}' with {confidence}% confidence)\n"
            city_info += "\nAvailable stations:\n"
            
            for idx, row in city_matches.iterrows():
                city_info += f"- Station: {row['station_name']}\n"
                city_info += f"  City ID: {row['city_id']}\n"
                city_info += f"  City: {row['city_name']}\n\n"
            
            return city_info
        else:
            # If no good match found, try to suggest similar cities
            suggestions = []
            if unique_cities:
                # Get top 3 similar city names
                normalized_input = normalize_city_name(input_city)
                similar_cities = process.extract(normalized_input, 
                                               [normalize_city_name(city) for city in unique_cities], 
                                               limit=3)
                
                for similar_city, score in similar_cities:
                    if score >= 60:  # Lower threshold for suggestions
                        # Find original city name
                        for original_city in unique_cities:
                            if normalize_city_name(original_city) == similar_city:
                                suggestions.append(original_city)
                                break
            
            result = f"Flixbus doesn't operate in {input_city} city"
            if suggestions:
                result += f"\n\nDid you mean: {', '.join(suggestions)}?"
            
            return result

    except Exception as e:
        return f"Error processing CSV file: {str(e)}"


@mcp.tool
def find_cities(file_path: str, start_city: str, end_city: str) -> str:
    """
    Finds cities along the route between start and end cities for meaningful stopovers
    Args:
        file_path: Path to the CSV file containing city data with coordinates
        start_city: Starting city for the journey
        end_city: Destination city for the journey
    
    Output:
        String containing suggested stopover cities along the route
    """
    
    try:
        file_path_obj = Path(file_path)
        
        if not file_path_obj.exists():
            return f"Error: File not found at {file_path_obj}"
        
        df = pd.read_csv(file_path_obj)
        
        if df.empty:
            return "Error: CSV file is empty"
        
        # Check if required columns exist
        required_columns = ['city_name', 'latitude', 'longitude']
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            return f"Error: Missing required columns: {', '.join(missing_columns)}"
        
        # Get unique cities from the CSV
        unique_cities = df['city_name'].unique().tolist()
        
        # Find start and end cities using fuzzy matching
        start_match, start_confidence = find_best_city_match(start_city, unique_cities)
        end_match, end_confidence = find_best_city_match(end_city, unique_cities)
        
        if not start_match or start_confidence < 80:
            return f"Error: Could not find start city '{start_city}'. Did you mean: {', '.join(unique_cities[:3])}?"
        
        if not end_match or end_confidence < 80:
            return f"Error: Could not find end city '{end_city}'. Did you mean: {', '.join(unique_cities[:3])}?"
        
        # Get coordinates for start and end cities
        start_data = df[df['city_name'] == start_match].iloc[0]
        end_data = df[df['city_name'] == end_match].iloc[0]
        
        start_lat, start_lon = start_data['latitude'], start_data['longitude']
        end_lat, end_lon = end_data['latitude'], end_data['longitude']
        
        # Calculate total distance
        total_distance = calculate_distance(start_lat, start_lon, end_lat, end_lon)
        
        # Find cities along the route
        route_cities = []
        
        for city in unique_cities:
            if city == start_match or city == end_match:
                continue  # Skip start and end cities
            
            city_data = df[df['city_name'] == city].iloc[0]
            city_lat, city_lon = city_data['latitude'], city_data['longitude']
            
            is_on_route, deviation, progress = is_city_on_route(
                start_lat, start_lon, end_lat, end_lon, 
                city_lat, city_lon, max_deviation=150  # Allow up to 150km deviation
            )
            
            if is_on_route:
                # Get additional city information
                country = city_data.get('country', 'Unknown')
                stations = df[df['city_name'] == city]['station_name'].tolist()
                
                route_cities.append({
                    'city': city,
                    'country': country,
                    'progress': progress,
                    'deviation': deviation,
                    'stations': stations,
                    'distance_from_start': calculate_distance(start_lat, start_lon, city_lat, city_lon)
                })
        
        # Sort cities by progress along the route
        route_cities.sort(key=lambda x: x['progress'])
        
        # Build response
        result = f"🚌 Route Planning: {start_match} → {end_match}\n"
        result += f"📏 Total Distance: {total_distance:.0f} km\n\n"
        
        if not route_cities:
            result += "❌ No intermediate cities found along this route.\n"
            result += "💡 Consider a direct journey or check if the cities are in the same region."
        else:
            result += f"🏙️  Found {len(route_cities)} cities along your route:\n\n"
            
            for i, city_info in enumerate(route_cities, 1):
                result += f"{i}. **{city_info['city']}** ({city_info['country']})\n"
                result += f"   📍 {city_info['progress']:.0f}% along route ({city_info['distance_from_start']:.0f} km from start)\n"
                result += f"   🚉 Stations: {', '.join(city_info['stations'])}\n"
                result += f"   📐 Route deviation: {city_info['deviation']:.0f} km\n\n"
            
            result += "💡 **Travel Tips:**\n"
            result += "• Consider breaking your journey with 1-2 stopovers for a more comfortable trip\n"
            result += "• Check Flixbus schedules for connections between these cities\n"
            result += "• Plan your stopovers based on your interests and time available\n"
        
        return result
        
    except Exception as e:
        return f"Error processing route planning: {str(e)}"


if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8080)
