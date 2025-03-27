import ollama
import sys
import os
import time

def create_modelfile():
    """Create a Modelfile for DeepSeek r1 distilled qwen 1.5B"""
    modelfile_content = """
FROM qwen:1.5b
SYSTEM "You are DeepSeek r1 distilled qwen 1.5B, a helpful AI assistant."
PARAMETER temperature 0.7
PARAMETER num_ctx 8192
"""
    
    # Write modelfile
    modelfile_path = "deepseek_modelfile"
    with open(modelfile_path, "w") as f:
        f.write(modelfile_content)
    
    return modelfile_path

def install_deepseek_model():
    """Download and install the DeepSeek r1 1.5B model"""
    model_name = "deepseek-r1:1.5b"
    print(f"Downloading {model_name}...")
    
    try:
        # Pull the model
        ollama.pull(model_name)
        print(f"Successfully installed {model_name}")
        return model_name
    except Exception as e:
        print(f"Error installing model: {e}")
        return None

def test_model(model_name):
    """Test the model with a simple prompt"""
    if not model_name:
        print("No model available to test")
        return
    
    prompt = "Write a hello world function in Python"
    print(f"\nTesting {model_name} with prompt: '{prompt}'")
    
    try:
        response = ollama.generate(model=model_name, prompt=prompt)
        print("\nModel Response:")
        print("-" * 40)
        print(response['response'])
        print("-" * 40)
        
        # Get model info
        model_info = ollama.show(model_name)
        print(f"\nModel Information:")
        print(f"Name: {model_info['name']}")
        print(f"Size: {model_info.get('size', 'Unknown')}")
        print(f"Modified: {model_info.get('modified_at', 'Unknown')}")
        print(f"Parameters: {model_info.get('parameters', 'Unknown')}")
    except Exception as e:
        print(f"Error testing model: {e}")

def main():
    print("DeepSeek Model Installer")
    print("=" * 40)
    
    # Check if Ollama service is running
    try:
        ollama.list()
        print("Ollama service is running")
    except Exception as e:
        print(f"Error connecting to Ollama service: {e}")
        print("Make sure the Ollama service is running with 'ollama serve'")
        sys.exit(1)
    
    # Install the model
    model_name = install_deepseek_model()
    
    # Test the model
    test_model(model_name)
    
    print("\nDone! The DeepSeek r1 1.5B model has been installed.")

if __name__ == "__main__":
    main() 