FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /src
COPY global.json Directory.Build.props ./
COPY src/AIRobot/AIRobot.csproj src/AIRobot/packages.lock.json ./src/AIRobot/
RUN dotnet restore src/AIRobot/AIRobot.csproj --locked-mode
COPY src/AIRobot/ ./src/AIRobot/
COPY models/ ./models/
RUN dotnet publish src/AIRobot/AIRobot.csproj -c Release --no-restore -o /out -p:UseAppHost=false

FROM mcr.microsoft.com/dotnet/runtime:10.0
RUN --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends libgomp1
WORKDIR /app
COPY --from=build /out/ ./
USER $APP_UID
ENTRYPOINT ["dotnet", "AIRobot.dll"]
CMD ["edge"]
