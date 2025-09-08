from fastmcp import FastMCP

mcp = FastMCP("Flix Booking MCP server")


@mcp.tool
def greet(name: str) -> str:
    return f"Hello, {name}!"


if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8080)
