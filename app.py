"""Start UDL Marks DB on this computer. The application itself lives in the udl/ package."""
import os

from udl import create_app

app = create_app()

if __name__ == '__main__':
    app.run(debug=os.environ.get("UDL_DEBUG") == "1")
