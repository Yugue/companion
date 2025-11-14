# GitHub Actions Workflows

This directory contains automated CI/CD workflows for the AI Screen Companion project.

## Workflows

### CI Workflow (`ci.yml`)

**Purpose**: Automatically runs tests on every code push to ensure code quality.

**Triggers**:
- Push to `main` or `master` branches
- Pull requests to `main` or `master` branches
- Only when Python files or requirements change

**What it does**:
1. Sets up Python environment (3.12, 3.13)
2. Installs dependencies from `requirements.txt`
3. Runs essential unit tests (`test_gemini_essential.py`)
4. Optionally checks code quality (formatting, imports)
5. Reports test results

**Test Matrix**:
- **OS**: macOS (since this is a macOS-specific application)
- **Python**: 3.12, 3.13 (latest stable versions)

## Setup Instructions

### 1. Add Secrets (Optional)

If you want to run integration tests with real API calls:

1. Go to your GitHub repository
2. Navigate to Settings → Secrets and variables → Actions
3. Add a new secret: `GEMINI_API_KEY` with your API key

> Note: Tests will still run without the API key using mocked responses.

### 2. Badge for README

Add this badge to your main README.md to show test status:

```markdown
![Tests](https://github.com/YOUR_USERNAME/YOUR_REPO/actions/workflows/ci.yml/badge.svg)
```

## Running Tests Locally

To run the same tests locally:

```bash
# Install dependencies
pip install -r requirements.txt

# Run essential tests
python test_gemini_essential.py

# Run all tests
python -m unittest discover -s . -p "test_*.py"
```

## Workflow Features

- **Caching**: Dependencies are cached for faster builds
- **Matrix Testing**: Tests multiple Python versions in parallel
- **Fail-fast**: Disabled to run all test combinations even if one fails
- **Artifacts**: Test results uploaded on failure for debugging
- **Code Quality**: Optional linting and formatting checks

## Customization

To modify the workflow:

1. Edit `.github/workflows/ci.yml`
2. Adjust the test matrix for different OS/Python combinations
3. Add more test files to the test run section
4. Configure additional secrets as needed

## Troubleshooting

If tests fail in CI but pass locally:

1. Check the Python version matches
2. Verify all dependencies are in `requirements.txt`
3. Ensure tests don't depend on local file paths
4. Check if macOS-specific features are properly mocked